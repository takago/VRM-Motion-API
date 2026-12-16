"""Authenticated PCM WebSocket with per-session Silero VAD state.

The existing voice-to-vrma Segmenter owns the sample-accurate utterance boundaries.
Only completed WAV utterances are returned; ASR/LLM uses the existing REST route.
"""
import asyncio
import hmac
import io
import logging
import os
import time
import wave
from functools import lru_cache

from fastapi import WebSocket, WebSocketDisconnect
from voice_to_vrma.audio.vad import FRAME, FRAME_BYTES, RATE, Segmenter
from .capture import websocket_auth_mode

VOICE_LIVE_PATH = '/v1/motions/voice/live'
MAX_SESSIONS = 4
MAX_IDLE_SECONDS = 15
logger = logging.getLogger('uvicorn.error')


@lru_cache(maxsize=1)
def model_session():
    import onnxruntime as ort
    options = ort.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1
    return ort.InferenceSession(os.getenv('MOTION_VAD_MODEL', '/opt/silero-vad/silero_vad.onnx'),
                                sess_options=options, providers=['CPUExecutionProvider'])


class VoiceDetector:
    """The model is shared; recurrent state and context belong to each socket."""
    def __init__(self, session=None):
        import numpy as np
        self.np = np
        self.session = session if session is not None else model_session()
        self.state = np.zeros((2, 1, 128), dtype=np.float32)
        self.context = np.zeros((1, 64), dtype=np.float32)

    def __call__(self, pcm):
        np = self.np
        audio = np.frombuffer(pcm, dtype='<i2').astype(np.float32).reshape(1, FRAME) / 32768
        x = np.concatenate((self.context, audio), axis=1)
        probability, self.state = self.session.run(None, {'input': x, 'state': self.state,
                                                          'sr': np.array(RATE, dtype=np.int64)})
        self.context = x[:, -64:].copy()
        return float(probability.item())


def wav_bytes(pcm):
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(RATE)
        wav.writeframes(pcm)
    return buf.getvalue()


async def live_voice(ws: WebSocket, load_config):
    auth_mode = websocket_auth_mode(ws.headers, ws.app.state.auth)
    if auth_mode is None:
        await ws.close(1008)
        return
    await ws.accept()
    admitted = False
    app = ws.app
    try:
        try:
            hello = await asyncio.wait_for(ws.receive_json(), 5)
            if not isinstance(hello, dict):
                raise ValueError('settings')
            if auth_mode == 'browser':
                token = hello.get('api_key')
                if not isinstance(token, str) or not hmac.compare_digest(('Bearer ' + token).encode(), app.state.auth):
                    raise ValueError('auth')
        except (ValueError, TypeError, KeyError, TimeoutError):
            await ws.close(1008, 'Invalid API key')
            return
        try:
            config = load_config()
            threshold = float(hello.get('threshold', config.vad.threshold))
            if not 0.1 <= threshold <= 0.95:
                raise ValueError('threshold')
        except Exception:
            await ws.close(1008, 'Voice disabled or invalid settings')
            return
        # Atomic on the event loop: no awaits between checking and incrementing.
        if getattr(app.state, 'voice_live_sessions', 0) >= MAX_SESSIONS:
            await ws.close(1013, 'Too many voice sessions')
            return
        app.state.voice_live_sessions = getattr(app.state, 'voice_live_sessions', 0) + 1
        admitted = True
        from dataclasses import replace
        segmenter = Segmenter(replace(config.vad, threshold=threshold))
        detector = await asyncio.to_thread(VoiceDetector)
        await ws.send_json({'type': 'ready'})
        start = time.monotonic()
        frames = 0
        while True:
            packet = await asyncio.wait_for(ws.receive(), MAX_IDLE_SECONDS)
            if packet['type'] == 'websocket.disconnect':
                return
            pcm = packet.get('bytes')
            if pcm is None or len(pcm) != FRAME_BYTES:
                await ws.close(1003, 'Expected 512 samples of PCM16')
                return
            frames += 1
            # Allow a short burst, but reject sustained non-realtime uploads.
            if frames * FRAME / RATE > 3 + 2 * (time.monotonic() - start):
                await ws.close(1008, 'Audio rate exceeded')
                return
            was_active = bool(segmenter.active)
            probability = await asyncio.to_thread(detector, pcm)
            utterance = segmenter.feed(pcm, probability)
            active = bool(segmenter.active)
            if active != was_active:
                await ws.send_json({'type': 'speech' if active else 'listening'})
            if utterance:
                await ws.send_bytes(wav_bytes(utterance.pcm))
    except WebSocketDisconnect:
        pass
    except TimeoutError:
        try:
            await ws.close(1001, 'Audio connection timed out')
        except (RuntimeError, WebSocketDisconnect, OSError):
            pass
    except Exception as exc:
        logger.warning('Voice live failed: %s', type(exc).__name__)
        try:
            await ws.close(1011, 'Voice detection failed')
        except (RuntimeError, WebSocketDisconnect, OSError):
            pass
    finally:
        if admitted:
            app.state.voice_live_sessions -= 1

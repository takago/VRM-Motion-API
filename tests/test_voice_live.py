import io
import wave
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from voice_to_vrma.config import Config
from motion_api.access import Access
from motion_api import voice_live


def make_app(monkeypatch, config=Config()):
    app = FastAPI()
    app.state.auth = b'Bearer key'
    app.add_middleware(Access)
    # Deterministic frame classifier; actual ONNX loading is checked in Docker.
    monkeypatch.setattr(voice_live, 'VoiceDetector', lambda: lambda pcm: float(pcm[0] != 0))
    @app.websocket(voice_live.VOICE_LIVE_PATH)
    async def live(ws: WebSocket):
        await voice_live.live_voice(ws, lambda: config)
    return app


@pytest.mark.parametrize('browser', [False, True])
def test_two_utterances_without_reconnect(monkeypatch, browser):
    app = make_app(monkeypatch)
    with TestClient(app) as client:
        headers = {'Origin':'http://testserver'} if browser else {'Authorization':'Bearer key'}
        with client.websocket_connect(voice_live.VOICE_LIVE_PATH, headers=headers) as ws:
            ws.send_json({'api_key':'key','threshold':0.5} if browser else {'threshold':0.5})
            assert ws.receive_json()['type'] == 'ready'
            for _ in range(2):
                for i in range(10): ws.send_bytes(b'\x01\x00'*512)
                assert ws.receive_json()['type'] == 'speech'
                for i in range(19): ws.send_bytes(bytes(1024))
                assert ws.receive_json()['type'] == 'listening'
                with wave.open(io.BytesIO(ws.receive_bytes()),'rb') as wav:
                    assert (wav.getframerate(),wav.getnchannels(),wav.getsampwidth()) == (16000,1,2)
                    assert wav.getnframes() >= 5120
    assert app.state.voice_live_sessions == 0


@pytest.mark.parametrize('origin,key,code', [('http://evil.test','key',1008),('http://testserver','wrong',1008)])
def test_auth(monkeypatch,origin,key,code):
    with TestClient(make_app(monkeypatch)) as client:
        with pytest.raises(WebSocketDisconnect) as exc:
            with client.websocket_connect(voice_live.VOICE_LIVE_PATH,headers={'Origin':origin}) as ws:
                ws.send_json({'api_key':key})
                ws.receive_json()
        assert exc.value.code == code


def test_invalid_frame(monkeypatch):
    app=make_app(monkeypatch)
    with TestClient(app) as client:
        with client.websocket_connect(voice_live.VOICE_LIVE_PATH, headers={'Authorization':'Bearer key'}) as ws:
            ws.send_json({})
            assert ws.receive_json()['type']=='ready'
            ws.send_bytes(b'bad')
            with pytest.raises(WebSocketDisconnect) as exc: ws.receive_json()
            assert exc.value.code==1003
    assert app.state.voice_live_sessions==0


def test_model_state_is_per_client():
    class Fake:
        def run(self, _, inputs):
            assert inputs['input'].shape == (1,576)
            assert inputs['sr'].item() == 16000
            return np.array([[0.75]],np.float32), inputs['state']+1
    model=Fake(); a=voice_live.VoiceDetector(model); b=voice_live.VoiceDetector(model)
    assert a(b'\xff\x7f'*512)==0.75
    assert a.state.sum()==256 and b.state.sum()==0
    assert np.all(a.context > .99) and not np.any(b.context)


def test_session_limit(monkeypatch):
    app=make_app(monkeypatch)
    app.state.voice_live_sessions=voice_live.MAX_SESSIONS
    with TestClient(app) as client:
        with client.websocket_connect(voice_live.VOICE_LIVE_PATH, headers={'Authorization':'Bearer key'}) as ws:
            ws.send_json({})
            with pytest.raises(WebSocketDisconnect) as exc: ws.receive_json()
            assert exc.value.code==1013
    assert app.state.voice_live_sessions==voice_live.MAX_SESSIONS

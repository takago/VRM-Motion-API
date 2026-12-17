"""Voice commands for the unified gateway; ASR/LLM only, reuse generate()."""
import base64
import binascii
import logging
import os
import socket
import ssl
from pathlib import Path
from typing import Literal

import httpx
from fastapi import APIRouter, Form, HTTPException, UploadFile, WebSocket, Request
from voice_to_vrma import VoiceToVRMA
from voice_to_vrma.config import ASR, LLM, Motion, Config
from .voice_env import read_voice_env
from .settings import current, language
from .voice_live import VOICE_LIVE_PATH, live_voice

logger = logging.getLogger("uvicorn.error")


def log_upstream_error(stage, exc):
    """Log diagnostic types/codes, never raw URLs, credentials or request bodies."""
    details = []
    seen = set()
    current = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        details.append(type(current).__name__)
        if isinstance(current, ssl.SSLCertVerificationError):
            details.append(f"certificate_verify_code={getattr(current, "verify_code", "unknown")}")
        elif isinstance(current, ssl.SSLError):
            details.append("TLS error")
        elif isinstance(current, socket.gaierror):
            details.append(f"DNS errno={current.errno}")
        elif isinstance(current, OSError) and current.errno is not None:
            details.append(f"errno={current.errno}")
        current = current.__cause__ or current.__context__
    if isinstance(exc, httpx.HTTPStatusError):
        details.append(f"HTTP {exc.response.status_code}")
    logger.warning("Voice-to-VRMA %s: %s", stage, " -> ".join(details))


AUDIO_LIMIT = 16 * 1024**2
AUDIO_SUFFIXES = {'.wav', '.mp3', '.flac', '.ogg', '.opus', '.webm', '.m4a', '.mp4', '.mpeg', '.mpga'}


def load_voice_config():
    try:
        values=current()
        settings = read_voice_env(values)
        if settings and values["LANGUAGE"]!="auto":settings["asr"]["language"]=values["LANGUAGE"]
        if settings is None:
            raise HTTPException(503, 'Voice-to-VRMA is disabled')
        return Config(asr=ASR(**settings['asr']), llm=LLM(**settings['llm']),
                      motion=Motion(**settings['motion']))
    except (ValueError, TypeError, KeyError, AttributeError):
        raise HTTPException(503, 'Invalid Voice-to-VRMA configuration') from None


async def plan_audio(file, duration, language_code=None):
    data = await file.read(AUDIO_LIMIT + 1)
    return await plan_bytes(data, file.filename, duration) if language_code is None else await plan_bytes(data,file.filename,duration,language_code)


async def plan_bytes(data, filename, duration, language_code=None):
    config = load_voice_config()
    if language_code is not None:
        from dataclasses import replace
        config=replace(config,asr=replace(config.asr,language=language(language_code)))
    name = Path(filename or '').name
    if Path(name).suffix.lower() not in AUDIO_SUFFIXES:
        raise HTTPException(415, 'Unsupported audio file extension')
    limit = min(AUDIO_LIMIT, config.audio.max_file_mb * 1024**2)
    if not data:
        raise HTTPException(422, 'Empty audio file')
    if len(data) > limit:
        raise HTTPException(413, 'Audio file too large')
    stage = 'ASR'
    def progress(event):
        nonlocal stage
        if event.type == 'llm.started':
            stage = 'LLM'
    try:
        context = ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE") or None)
    except (OSError, ValueError) as exc:
        log_upstream_error('TLS configuration', exc)
        raise HTTPException(503, 'Voice-to-VRMA TLS configuration failed') from None
    try:
        async with httpx.AsyncClient(verify=context, follow_redirects=False, trust_env=False) as client:
            pipeline = VoiceToVRMA(config, client=client)
            return await pipeline.prepare(data, filename=name, duration=duration, on_event=progress)
    except httpx.TimeoutException as exc:
        log_upstream_error(stage, exc)
        raise HTTPException(504, f'{stage} timed out') from None
    except httpx.HTTPStatusError as exc:
        log_upstream_error(stage, exc)
        code = exc.response.status_code
        raise HTTPException(502 if code != 429 else 429, f'{stage} rejected request (HTTP {code})') from None
    except httpx.HTTPError as exc:
        log_upstream_error(stage, exc)
        raise HTTPException(502, f'{stage} connection failed') from None
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise HTTPException(422 if duration is not None and not 0 < duration <= 60 else 502, f'{stage} returned an invalid motion plan or audio response') from None


def create_voice_router(generate, Generate):
    router = APIRouter()
    @router.websocket(VOICE_LIVE_PATH)
    async def voice_live(ws: WebSocket):
        await live_voice(ws, load_voice_config)

    @router.get('/v1/motions/voice/status')
    async def voice_status():
        try:
            load_voice_config()
        except HTTPException:
            return {'configured': False}
        return {'configured': True}

    @router.post('/v1/motions/voice/prepare')
    async def prepare(file: UploadFile, request: Request, duration: float | None = Form(None, gt=0, le=60), language: str | None = Form(None), output_language: str | None = Form(None)):
        from .settings import language as check_language
        target=check_language(output_language or current()["OUTPUT_LANGUAGE"],output=True)
        plan = await plan_audio(file, duration) if language is None else await plan_audio(file,duration,language)
        label=plan.prompt
        if target!="en" and label:
            try:label=await request.app.state.languages.translate(label,"en",target,"prompt")
            except HTTPException:pass
        return {'transcript': plan.transcript, 'prompt': plan.prompt, 'duration': plan.duration,
                'is_motion': plan.is_motion, 'timings': plan.timings, 'display_prompt':label}

    @router.post('/v1/motions/voice')
    async def voice(file: UploadFile, duration: float | None = Form(None, gt=0, le=60),
                    model: Literal['ardy'] = Form('ardy'), steps: int | None = Form(None, ge=1, le=10),
                    stream: bool = Form(False), response_format: Literal['vrma', 'json'] = Form('vrma'),
                    seed: int | None = Form(None, ge=0, le=4294967295),
                    language: str | None = Form(None), session_id: str | None = Form(None), initialPose: str | None = Form(None), targetPose: str | None = Form(None)):
        plan = await plan_audio(file, duration) if language is None else await plan_audio(file,duration,language)
        if not plan.is_motion:
            raise HTTPException(422, 'No motion command detected')
        import json
        try:
            poses={k:json.loads(v) for k,v in (("initialPose",initialPose),("targetPose",targetPose)) if isinstance(v,str)}
        except ValueError as e: raise HTTPException(422,"Invalid pose JSON") from e
        return await generate(Generate(model=model, input=plan.prompt, duration=plan.duration,
            **({"language":"en"} if "language" in Generate.model_fields else {}),
            session_id=session_id if isinstance(session_id,str) else None, **poses,
            steps=steps, stream=stream, response_format=response_format, seed=seed))
    return router


async def plan_base64(audio_base64, filename, duration=None):
    # MCP requests have a smaller overall JSON body limit than multipart REST.
    if len(audio_base64) > 1398104:
        raise HTTPException(413, 'MCP audio exceeds 1 MiB; use REST for larger files')
    try:
        audio = base64.b64decode(audio_base64, validate=True)
    except (ValueError, binascii.Error):
        raise HTTPException(422, 'Invalid base64 audio') from None
    if len(audio) > 1024**2:
        raise HTTPException(413, 'MCP audio exceeds 1 MiB')
    return await plan_bytes(audio, filename, duration)

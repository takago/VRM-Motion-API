"""Unified VRMA gateway. Backends retain ownership of model inference."""

import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urlencode

import httpx
from fastapi import (
    FastAPI,
    Form,
    HTTPException,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from . import __version__
from .mcp_api import MotionStore, build_server
from .capture import CaptureBackend, create_capture_router
from .access import Access, error
from .backend import Backend
from .pose import resolve, ardy_pose
from .pose_session import PoseSessions, router as pose_router
from .video_env import read_video_env
from .protocol import LIMIT, MODELS, GEN, REC
from .transport import (UpstreamStream, close_response, lines_limited,
                        read_limited, relay_pair)


class Generate(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    model: Literal["ardy"] = "ardy"
    input: str = Field(min_length=1)
    response_format: Literal["vrma", "json"] = "vrma"
    duration: float | None = Field(default=None, gt=0, le=3600)
    steps: int | None = Field(default=None, ge=1, le=10, strict=True)
    stream: StrictBool = False
    seed: int | None = Field(default=None, ge=0, le=4294967295, strict=True)
    low_latency: StrictBool | None = None
    continuous: StrictBool | None = None
    segments: list[dict] | None = None
    session_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    initialPose: dict | None = None
    targetPose: dict | None = None
    waypoints: list[dict] | None = None


@asynccontextmanager
async def lifespan(app):
    key = os.getenv("MOTION_API_KEY", "").strip()
    if not key:
        raise RuntimeError("Set MOTION_API_KEY")
    app.state.poses = PoseSessions()
    app.state.auth = f"Bearer {key}".encode()
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(600, connect=5), trust_env=False
    ) as client:
        app.state.backends = {
            GEN: Backend(
                "TEXT_TO_VRMA_URL",
                "http://text-to-vrma:8787",
                "TEXT_TO_MOTION_API_TOKEN",
                client,
            ),
            REC: Backend(
                "VRMA_TO_TEXT_URL",
                "http://vrma-to-text:28002",
                "VRMA_TO_TEXT_API_KEY",
                client,
            ),
        }
        app.state.store = MotionStore(
            LIMIT, os.getenv("MOTION_PUBLIC_BASE_URL") or "http://127.0.0.1:28003"
        )
        app.state.capture = CaptureBackend(Backend(
            "VIDEO_TO_VRMA_URL", "", "CAPTURE_API_KEY", client, url=read_video_env()
        ))
        # Separate optional backend so existing generation/recognition contracts stay intact.
        server = build_server(app.state.store, health, generate, recognize, Generate,
                              capture=lambda: app.state.capture, poses=lambda: app.state.poses)
        app.state.mcp = server.streamable_http_app()
        async with server.session_manager.run():
            yield


app = FastAPI(
    title="VRM-Motion-Engine",
    version=__version__,
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
)
app.add_middleware(Access)


@app.exception_handler(HTTPException)
async def http_error(request, exc):
    return error(exc.status_code, exc.detail, exc.headers)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    issue = exc.errors()[0]
    return error(422, f"{'.'.join(map(str, issue['loc']))}: {issue['msg']}")


@app.get("/livez")
async def live():
    return {"status": "ok"}


@app.get("/health")
async def health():
    backends = app.state.backends
    *results, capture = await asyncio.gather(
        *(b.probe() for b in backends.values()), app.state.capture.probe()
    )
    states = [r["status"] for r in results] + [capture["status"]]
    status = (
        "unavailable"
        if "ok" not in states
        else "degraded"
        if "unavailable" in states
        else "ok"
    )
    return {
        "status": status,
        "version": __version__,
        "backends": {**dict(zip(backends, results)), "capture": capture},
    }


@app.get("/v1/models")
async def models():
    data = await health()
    return {
        "object": "list",
        "data": [
            {"object": "model", "id": name, "created": 0, "owned_by": backend}
            for backend, result in data["backends"].items()
            for name in result["models"]
        ],
    }


def sse(obj):
    return "data: " + json.dumps(obj, ensure_ascii=False) + "\n\n"


async def events(upstream, generation):
    try:
        async for line in lines_limited(upstream):
            if not line.strip():
                continue
            if not generation:
                if not line.startswith("data:"):
                    continue
                line = line[5:].strip()
                if line == "[DONE]":
                    yield "data: [DONE]\n\n"
                    return
            event = json.loads(line)
            kind = event.get("type")
            if kind == "error":
                break
            if kind not in (("meta", "chunk", "final") if generation else ("caption",)):
                raise ValueError()
            yield sse(event)
            if kind == "final":
                yield "data: [DONE]\n\n"
                return
    except (httpx.HTTPError, ValueError, AttributeError):
        pass
    finally:
        await close_response(upstream)
    yield sse(
        {
            "type": "error",
            "error": {"message": "Incomplete backend stream", "code": 502},
        }
    )


async def relay(upstream, stream, generation, binary=False):
    if stream:
        return UpstreamStream(
            upstream, events(upstream, generation),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    try:
        data = await read_limited(upstream)
        if binary:
            if not data.startswith(b"glTF"):
                raise ValueError()
            return Response(
                data,
                media_type="model/gltf-binary",
                headers={"Content-Disposition": 'attachment; filename="motion.vrma"'},
            )
        result = json.loads(data)
        if not isinstance(result, dict):
            raise ValueError()
        if not generation:
            result["model"] = "mg-motionllm-" + result["mode"]
        else:
            result["model"] = "ardy"
        return JSONResponse(result)
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(502, "Invalid backend response") from exc
    finally:
        await close_response(upstream)


@app.post("/v1/motions/generations")
async def generate(body: Generate):
    if not body.input.strip():
        raise HTTPException(422, "Empty input")
    payload = body.model_dump(
        exclude_none=True, exclude={"model", "input", "response_format", "session_id", "initialPose", "targetPose"}
    )
    initial = resolve(getattr(app.state,"poses",None), body.initialPose, body.session_id)
    target = resolve(None, body.targetPose, None)
    if initial is not None: payload["initialPose"] = ardy_pose(initial)
    if target is not None: payload["targetPose"] = ardy_pose(target)
    payload.update(
        prompt=body.input,
        engine="ardy",
        format=body.response_format,
        planner="none",
        use_jev=False,
    )
    r = await app.state.backends[GEN].post("/v1/motions", json=payload)
    return await relay(r, body.stream, True, body.response_format == "vrma")


from .voice import create_voice_router

app.include_router(create_voice_router(generate, Generate))
app.include_router(create_capture_router())
app.include_router(pose_router)

@app.post("/v1/motions/descriptions")
async def describe(
    file: UploadFile,
    model: str = Form("mg-motionllm-m2t"),
    stream: bool = Form(False),
    window: float = Form(4),
    hop: float = Form(2),
):
    if model not in MODELS:
        raise HTTPException(404, "Unknown model")
    data = await read_vrma(file)
    return await recognize(data, model, stream, window, hop)


async def read_vrma(file):
    if not (file.filename or "").lower().endswith(".vrma"):
        raise HTTPException(415, "Expected a VRMA file")
    data = await file.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise HTTPException(413, "File too large")
    return data


@app.post("/v1/motions/files")
async def upload_motion(file: UploadFile):
    return app.state.store.save(await read_vrma(file))


@app.get("/v1/motions/files/{motion_id}")
async def download_motion(motion_id: str):
    return Response(
        app.state.store.get(motion_id),
        media_type="model/gltf-binary",
        headers={
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": 'attachment; filename="motion.vrma"',
        },
    )


async def recognize(data, model, stream, window, hop):
    fields = {"detailed": str(MODELS[model] == "m2dt").lower()}
    if stream:
        fields.update(window=str(window), hop=str(hop))
    r = await app.state.backends[REC].post(
        "/v1/motions/stream" if stream else "/v1/motions/describe",
        files={"file": ("motion.vrma", data, "model/gltf-binary")},
        data=fields,
    )
    return await relay(r, stream, False)


@app.websocket("/v1/motions/realtime")
async def realtime(
    ws: WebSocket,
    model: str = "mg-motionllm-m2t",
    window: float = 4,
    hop: float = 2,
    policy: Literal["latest", "all"] = "latest",
):
    backend = app.state.backends[REC]
    await ws.accept()
    if not backend.url or model not in MODELS:
        await ws.send_json(
            {"type": "error", "detail": "Disabled backend or invalid model"}
        )
        await ws.close(1008)
        return
    params = urlencode(
        dict(window=window, hop=hop, policy=policy, detailed=MODELS[model] == "m2dt")
    )
    url = "ws" + backend.url[4:] + "/v1/motions/realtime?" + params
    try:
        async with connect(
            url,
            additional_headers=backend.headers,
            proxy=None,
            open_timeout=5,
            max_size=LIMIT,
            close_timeout=2,
        ) as remote:

            async def upload():
                while True:
                    msg = await ws.receive()
                    if msg["type"] == "websocket.disconnect":
                        return
                    await remote.send(
                        msg["bytes"] if msg.get("bytes") is not None else msg["text"]
                    )

            async def download():
                async for message in remote:
                    await ws.send_text(message)
                await ws.close(1000)

            await relay_pair(upload, download)
    except WebSocketDisconnect:
        return
    except (OSError, WebSocketException, TimeoutError, RuntimeError):
        try:
            await ws.send_json({"type": "error", "detail": "Recognition connection failed"})
            await ws.close(1011)
        except (RuntimeError, WebSocketDisconnect, OSError):
            pass


UI = Path(__file__).with_name("ui")
app.mount("/ui", StaticFiles(directory=UI), name="ui")


@app.get("/", include_in_schema=False)
async def studio():
    return FileResponse(UI / "index.html")

"""Unified VRMA gateway. Backends retain ownership of model inference."""

import asyncio
import hmac
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urlencode, urlsplit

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
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from starlette.datastructures import Headers
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from . import __version__
from .mcp_api import MotionStore, build_server
from .capture import CaptureBackend, CAMERA_PATH, camera_origin_ok, create_capture_router

LIMIT = 16 * 1024**2
MODELS = {"mg-motionllm-m2t": "m2t", "mg-motionllm-m2dt": "m2dt"}
GEN = "generation"
REC = "recognition"


def error(status, message, headers=None):
    return JSONResponse(
        {
            "error": {
                "message": message,
                "type": "invalid_request_error" if status < 500 else "backend_error",
                "code": status,
            }
        },
        status,
        headers=headers,
    )


class Access:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        ws = scope["type"] == "websocket"
        if (
            not ws
            and scope["method"] in ("GET", "HEAD")
            and (scope["path"] == "/" or scope["path"].startswith("/ui/"))
        ):

            async def secure(message):
                if message["type"] == "http.response.start":
                    message["headers"].extend(
                        [
                            (
                                b"content-security-policy",
                                b"default-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; connect-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
                            ),
                            (b"x-content-type-options", b"nosniff"),
                            (b"cache-control", b"no-cache"),
                        ]
                    )
                await send(message)

            return await self.app(scope, receive, secure)
        # Browser camera WebSocket authenticates its first message; other WS routes remain header-only.
        if ws and CAMERA_PATH.fullmatch(scope["path"]):
            if not camera_origin_ok(headers):
                return await send({"type": "websocket.close", "code": 1008})
            return await self.app(scope, receive, send)
        if scope["path"] != "/livez":
            expected = scope["app"].state.auth
            bearer = hmac.compare_digest(
                headers.get("authorization", "").encode(), expected
            )
            if not bearer and (
                ws or not scope["app"].state.store.authorized_download(scope)
            ):
                if ws:
                    return await send({"type": "websocket.close", "code": 1008})
                return await error(
                    401, "Invalid API key", {"WWW-Authenticate": "Bearer"}
                )(scope, receive, send)
        if ws:
            if "origin" in headers:
                return await send({"type": "websocket.close", "code": 1008})
            return await self.app(scope, receive, send)
        length = headers.get("content-length", "0")
        maximum = (
            LIMIT + 65536
            if scope["path"] in ("/v1/motions/descriptions", "/v1/motions/files", "/v1/motions/voice", "/v1/motions/voice/prepare")
            else 2 * 1024**2
        )
        if not length.isdecimal() or len(length) > 12 or int(length) > maximum:
            return await error(413, "Request too large")(scope, receive, send)
        total = 0

        async def bounded():
            nonlocal total
            msg = await receive()
            total += len(msg.get("body", b""))
            if total > maximum:
                raise HTTPException(413, "Request too large")
            return msg

        if scope["path"] in ("/mcp", "/mcp/"):
            if "origin" in headers:
                return await error(403, "Browser origin not allowed")(
                    scope, receive, send
                )
            return await scope["app"].state.mcp(
                {**scope, "path": "/mcp"}, receive, send
            )
        await self.app(scope, bounded, send)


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
    initialPose: dict | None = None
    targetPose: dict | None = None
    waypoints: list[dict] | None = None


class Backend:
    def __init__(self, env, default, token, client):
        self.url = os.getenv(env, default).strip().rstrip("/")
        parts = urlsplit(self.url)
        if self.url and (
            parts.scheme not in ("http", "https")
            or not parts.hostname
            or parts.username
            or parts.fragment
            or parts.query
        ):
            raise ValueError(f"Invalid {env}")
        key = os.getenv(token, "").strip()
        self.headers = {"Authorization": "Bearer " + key} if key else {}
        self.client = client

    async def probe(self):
        if not self.url:
            return {"status": "disabled", "models": []}
        try:
            r = await self.client.get(
                self.url + "/health", headers=self.headers, timeout=3
            )
            r.raise_for_status()
            info = r.json()
            if info.get("status") != "ok":
                raise ValueError()
            if "engines" in info:
                names = ["ardy"] if "ardy" in info["engines"] else []
            else:
                names = [m for m, k in MODELS.items() if k in info["models"]]
            return {"status": "ok" if names else "unavailable", "models": names}
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            return {"status": "unavailable", "models": []}

    async def post(self, path, **kwargs):
        if not self.url:
            raise HTTPException(503, "Backend disabled")
        req = self.client.build_request(
            "POST", self.url + path, headers=self.headers, **kwargs
        )
        try:
            r = await self.client.send(req, stream=True)
        except httpx.TimeoutException as exc:
            raise HTTPException(504, "Backend timeout") from exc
        except httpx.HTTPError as exc:
            raise HTTPException(503, "Backend unavailable") from exc
        if not r.is_success:
            await r.aclose()
            if r.status_code in (400, 409, 413, 415, 422, 429, 503, 504):
                raise HTTPException(
                    r.status_code,
                    "Backend busy"
                    if r.status_code == 429
                    else "Backend rejected request or unavailable",
                )
            raise HTTPException(502, "Backend request failed")
        return r


@asynccontextmanager
async def lifespan(app):
    key = os.getenv("MOTION_API_KEY", "").strip()
    if not key:
        raise RuntimeError("Set MOTION_API_KEY")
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
            "VIDEO_TO_VRMA_URL", "", "CAPTURE_API_KEY", client
        ))
        # Separate optional backend so existing generation/recognition contracts stay intact.
        server = build_server(app.state.store, health, generate, recognize, Generate,
                              capture=lambda: app.state.capture)
        app.state.mcp = server.streamable_http_app()
        async with server.session_manager.run():
            yield


app = FastAPI(
    title="VRM-Motion-API",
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
    results = await asyncio.gather(*(b.probe() for b in backends.values()))
    capture = await app.state.capture.probe()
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
        async for line in upstream.aiter_lines():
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
        await upstream.aclose()
    yield sse(
        {
            "type": "error",
            "error": {"message": "Incomplete backend stream", "code": 502},
        }
    )


async def relay(upstream, stream, generation, binary=False):
    if stream:
        return StreamingResponse(
            events(upstream, generation),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    try:
        data = await upstream.aread()
        if binary:
            if not data.startswith(b"glTF"):
                raise ValueError()
            return Response(
                data,
                media_type="model/gltf-binary",
                headers={"Content-Disposition": 'attachment; filename="motion.vrma"'},
            )
        result = upstream.json()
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
        await upstream.aclose()


@app.post("/v1/motions/generations")
async def generate(body: Generate):
    if not body.input.strip():
        raise HTTPException(422, "Empty input")
    payload = body.model_dump(
        exclude_none=True, exclude={"model", "input", "response_format"}
    )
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

            tasks = [asyncio.create_task(upload()), asyncio.create_task(download())]
            try:
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
    except WebSocketDisconnect:
        return
    except (OSError, WebSocketException, TimeoutError):
        await ws.send_json({"type": "error", "detail": "Recognition connection failed"})
        await ws.close(1011)


UI = Path(__file__).with_name("ui")
app.mount("/ui", StaticFiles(directory=UI), name="ui")


@app.get("/", include_in_schema=False)
async def studio():
    return FileResponse(UI / "index.html")

"""Streamable HTTP tools and short-lived VRMA handles for a single API process."""

import hmac
import json
import re
import secrets
import time
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import HTTPException
from mcp.server.fastmcp import FastMCP
from pydantic import Field

TTL = 600
FILE_PATH = re.compile(r"/v1/motions/files/[A-Za-z0-9_-]{32}")
SIGNED_QUERY = re.compile(rb"expires=([0-9]{1,12})&sig=([a-f0-9]{64})")


class MotionStore:
    def __init__(self, limit, public_base):
        base = urlsplit(public_base)
        if (
            base.scheme not in ("https", "http")
            or not base.hostname
            or base.username is not None
            or base.query
            or base.fragment
            or any(c.isspace() for c in public_base)
            or chr(92) in public_base
            or base.port == 0
        ):
            raise ValueError("Invalid MOTION_PUBLIC_BASE_URL")
        self.public_base = public_base.rstrip("/")
        self.secret = secrets.token_bytes(32)
        self.limit = limit
        self.entries = {}

    def signature(self, path, expires):
        message = f"GET\n{path}\n{expires}".encode()
        return hmac.digest(self.secret, message, "sha256").hex()

    def authorized_download(self, scope):
        path = scope["path"]
        if scope.get("method") != "GET" or not FILE_PATH.fullmatch(path):
            return False
        match = SIGNED_QUERY.fullmatch(scope["query_string"])
        if not match:
            return False
        expires, signature = match.groups()
        return int(expires) > time.time() and hmac.compare_digest(
            self.signature(path, expires.decode()).encode(), signature
        )

    def purge(self):
        now = time.monotonic()
        while self.entries:
            key = next(iter(self.entries))
            if self.entries[key][0] > now:
                break
            del self.entries[key]

    def save(self, data):
        if len(data) > self.limit:
            raise HTTPException(413, "VRMA exceeds storage limit")
        if not data.startswith(b"glTF"):
            raise HTTPException(415, "Expected binary VRMA")
        self.purge()
        if len(self.entries) >= 8:
            del self.entries[next(iter(self.entries))]
        key = secrets.token_urlsafe(24)
        self.entries[key] = (time.monotonic() + TTL, data)
        path = f"/v1/motions/files/{key}"
        expires = int(time.time()) + TTL
        signature = self.signature(path, expires)
        return {
            "motion_id": key,
            "download_path": path,
            "download_url": f"{self.public_base}{path}?expires={expires}&sig={signature}",
            "expires_in": TTL,
            "bytes": len(data),
        }

    def get(self, key):
        self.purge()
        if key not in self.entries:
            raise HTTPException(404, "Motion unknown or expired")
        return self.entries[key][1]


def build_server(store, health, generate, recognize, request_type, capture=None, poses=None):
    # The gateway authenticates every request and rejects browser Origins.
    server = FastMCP(
        "VRM-Motion-Engine",
        host="0.0.0.0",
        log_level="WARNING",
        max_request_body_size=2 * 1024**2,
        stateless_http=True,
        json_response=True,
    )

    @server.tool()
    async def motion_status() -> dict[str, object]:
        """Check generation, recognition and capture backends and available motion models."""
        return await health()

    @server.tool()
    async def generate_motion(
        prompt: Annotated[str, Field(min_length=1, max_length=2000)],
        duration: Annotated[float, Field(gt=0, le=60)] | None = None,
        steps: Annotated[int, Field(ge=1, le=10)] | None = None,
        seed: Annotated[int, Field(ge=0, le=4294967295)] | None = None,
        session_id: str | None = None, initialPose: dict | None = None, targetPose: dict | None = None,
    ) -> dict[str, object]:
        """Generate VRMA from a motion prompt in the configured input language. Duration in seconds. Returns a temporary motion_id for describe_motion and a temporary download_url. Give the user the complete download_url as a clickable link without modifying its query string. Does not play the motion."""
        body = request_type(input=prompt, duration=duration, steps=steps, seed=seed, session_id=session_id, initialPose=initialPose, targetPose=targetPose)
        result = await generate(body)
        return store.save(result.body)

    @server.tool()
    async def generate_motion_from_voice(
        audio_base64: Annotated[str, Field(min_length=1, max_length=1398104)],
        filename: str = "input.wav",
        duration: Annotated[float, Field(gt=0, le=60)] | None = None,
        steps: Annotated[int, Field(ge=1, le=10)] | None = None,
        seed: Annotated[int, Field(ge=0, le=4294967295)] | None = None,
        session_id: str | None = None, initialPose: dict | None = None, targetPose: dict | None = None,
    ) -> dict[str, object]:
        """Generate VRMA from a spoken motion command encoded as base64 audio (max 1 MiB). Returns transcript, English prompt and temporary signed download URL. Use REST /v1/motions/voice for larger files. Does not play the motion."""
        from .voice import plan_base64

        plan = await plan_base64(audio_base64, filename, duration)
        if not plan.is_motion:
            return {"is_motion": False, "transcript": plan.transcript}
        body = request_type(input=plan.prompt, language="en", duration=plan.duration, steps=steps, seed=seed, session_id=session_id, initialPose=initialPose, targetPose=targetPose)
        result = await generate(body)
        return {**store.save(result.body), "is_motion": True,
                "transcript": plan.transcript, "prompt": plan.prompt, "duration": plan.duration}

    @server.tool()
    async def describe_motion(
        motion_id: str, detailed: bool = False, output_language: str | None = None
    ) -> dict[str, object]:
        """Describe a generated or uploaded VRMA by motion_id. Use detailed only when mg-motionllm-m2dt is available."""
        model = "mg-motionllm-m2dt" if detailed else "mg-motionllm-m2t"
        response = await recognize(store.get(motion_id), model, False, None, None, output_language)
        return json.loads(response.body)

    if capture is not None:
        from .capture import CaptureStart, capture_id

        @server.tool()
        async def capture_sources() -> dict[str, object]:
            """List configured video sources and capture readiness. Browser camera requires a separate WebUI connection."""
            return await capture().json('GET', '/health', timeout=5)

        @server.tool()
        async def start_capture(source: str, duration: Annotated[float, Field(gt=0, le=600)] = 30,
                                fps: Annotated[int, Field(ge=5, le=60)] = 30,
                                root_motion: bool = False, initialPose: dict | None = None, session_id: str | None = None) -> dict[str, object]:
            """Start recording a configured network video source, not an arbitrary URL or browser camera. Returns capture id; send video separately."""
            if source == 'browser-camera':
                raise HTTPException(400, 'Use VRM Motion Engine WebConsole for browser camera')
            body = CaptureStart(source=source, fps=fps, max_duration=duration,
                                root_motion=root_motion, preview=False, initialPose=initialPose)
            from .pose import resolve
            initial=resolve(poses() if poses else None,initialPose,session_id)
            payload=body.model_dump(exclude={'session_id','initialPose'})
            if initial is not None:payload['initialPose']=initial
            return await capture().json('POST', payload=payload)

        @server.tool()
        async def capture_status(capture_id_value: str) -> dict[str, object]:
            """Read capture state and FPS using its capture id."""
            return await capture().json('GET', '/' + capture_id(capture_id_value))

        @server.tool()
        async def stop_capture(capture_id_value: str) -> dict[str, object]:
            """Request stop; poll capture_status until recording is finished."""
            return await capture().json('POST', '/' + capture_id(capture_id_value) + '/stop')

        @server.tool()
        async def download_capture(capture_id_value: str) -> dict[str, object]:
            """Return a temporary signed VRMA download URL and motion_id for a finished recording (max 16 MiB). Give the full URL unchanged."""
            return store.save(await capture().file(capture_id_value, store.limit))

    return server

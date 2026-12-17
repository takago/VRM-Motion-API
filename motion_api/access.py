"""Gateway authentication, origin checks and request size protection."""
import hmac
from fastapi import HTTPException
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from .capture import CAMERA_PATH, websocket_auth_mode
from .protocol import LIMIT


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
        # Native camera and voice clients authenticate the handshake.
        # The same-origin browser UI can instead authenticate its first message.
        if ws and (CAMERA_PATH.fullmatch(scope["path"]) or scope["path"] in ("/v1/motions/voice/live", "/v1/motions/poses/realtime")):
            if websocket_auth_mode(headers, scope["app"].state.auth) is None:
                return await send({"type": "websocket.close", "code": 1008})
            return await self.app(scope, receive, send)
        if scope["path"] != "/livez":
            settings_path = scope["path"] == "/v1/motions/settings" or scope["path"].startswith("/v1/motions/settings/")
            if settings_path:
                admin = scope["app"].state.settings.admin
                if not admin:return await error(503,"Administration disabled")(scope,receive,send)
                expected = ("Bearer " + admin).encode()
            else:expected = scope["app"].state.auth
            bearer = hmac.compare_digest(
                headers.get("authorization", "").encode(), expected
            )
            if not bearer and (
                settings_path or ws or not scope["app"].state.store.authorized_download(scope)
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

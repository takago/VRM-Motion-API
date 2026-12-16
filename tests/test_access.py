from fastapi import FastAPI
from fastapi.testclient import TestClient
from types import SimpleNamespace
from motion_api.access import Access


def test_gateway_access():
    app = FastAPI()
    app.state.auth = b'Bearer key'
    app.state.store = SimpleNamespace(authorized_download=lambda scope: False)
    app.add_middleware(Access)
    @app.get('/')
    async def home():
        return {'ok': True}
    @app.get('/health')
    async def health():
        return {'ok': True}
    @app.post('/v1/motions/generations')
    async def generate():
        return {'ok': True}
    with TestClient(app) as client:
        assert 'frame-ancestors' in client.get('/').headers['content-security-policy']
        assert client.get('/health').status_code == 401
        assert client.get('/health', headers={'Authorization': 'Bearer key'}).status_code == 200
        assert client.post('/v1/motions/generations', headers={'Authorization': 'Bearer key', 'Content-Length': str(3 * 1024**2)}).status_code == 413


def test_native_and_browser_websocket_access():
    from fastapi import WebSocket
    from starlette.websockets import WebSocketDisconnect
    import pytest

    app = FastAPI()
    app.state.auth = b'Bearer key'
    app.add_middleware(Access)
    @app.websocket('/v1/motions/captures/{id}/camera')
    @app.websocket('/v1/motions/voice/live')
    async def ws_route(ws: WebSocket):
        await ws.accept()
        await ws.close()
    with TestClient(app) as client:
        for path in ('/v1/motions/captures/'+'a'*32+'/camera', '/v1/motions/voice/live'):
            for headers in ({}, {'Authorization':'Bearer wrong'},
                            {'Origin':'http://testserver','Authorization':'Bearer wrong'},
                            {'Origin':'http://evil.example','Authorization':'Bearer key'}):
                with pytest.raises(WebSocketDisconnect) as exc:
                    with client.websocket_connect(path, headers=headers):
                        pass
                assert exc.value.code == 1008
            for headers in ({'Authorization':'Bearer key'}, {'Origin':'http://testserver'}):
                with client.websocket_connect(path, headers=headers):
                    pass

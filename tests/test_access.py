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

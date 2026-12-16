"""Capture transport tests run without GPU or other model backends."""
import json
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from motion_api.capture import CaptureBackend, create_capture_router, PREFIX

ID = 'a' * 32

@pytest.fixture
def capture():
    calls=[]
    def handler(r):
        calls.append(r)
        assert r.headers['Authorization']=='Bearer backend-key'
        suffix=r.url.path.removeprefix(PREFIX)
        if suffix=='/health': return httpx.Response(200,json={'ready':True,'model':'medium-commercial','source_options':[]})
        if suffix=='/current': return httpx.Response(200,content=b'null')
        if suffix=='':
            body=json.loads(r.content)
            assert body['source']=='browser-camera' and body['fps']==30 and body['preview']
            return httpx.Response(202,json={'id':ID,'state':'waiting'})
        if suffix.endswith('/preview'): return httpx.Response(200,content=b'jpeg')
        if suffix.endswith('/stream'): return httpx.Response(200,content=b'data: {"type":"chunk"}\n\ndata: [DONE]\n\n')
        if suffix.endswith('/file'): return httpx.Response(200,content=b'glTFtest')
        return httpx.Response(200,json={'id':ID,'state':'running'})
    app=FastAPI()
    backend=SimpleNamespace(url='http://capture',headers={'Authorization':'Bearer backend-key'},client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    app.state.capture=CaptureBackend(backend)
    app.state.auth=b'Bearer gateway-key'
    app.include_router(create_capture_router())
    with TestClient(app) as c: yield c, app, calls


def test_capture_routes(capture):
    c,app,calls=capture
    assert c.get(PREFIX+'/health').json()['ready']
    assert c.get(PREFIX+'/current').json() is None
    assert c.post(PREFIX,json={}).status_code==202
    assert c.get(PREFIX+'/'+ID).json()['state']=='running'
    assert c.post(PREFIX+'/'+ID+'/stop').status_code==200
    assert c.get(PREFIX+'/'+ID+'/pose').status_code==200
    assert c.get(PREFIX+'/'+ID+'/preview').content==b'jpeg'
    assert c.get(PREFIX+'/'+ID+'/file').content==b'glTFtest'
    r=c.get(PREFIX+'/'+ID+'/stream')
    assert r.text.endswith('data: [DONE]\n\n') and r.headers['x-accel-buffering']=='no'
    assert c.get(PREFIX+'/not-a-capture/pose').status_code==404
    assert c.post(PREFIX,json={'source':'camera','fps':61}).status_code==422
    assert c.post(PREFIX,json={'max_duration':0,'record':True}).status_code==400
    assert c.post(PREFIX,json={'url':'http://example.org'}).status_code==422
    assert len(calls)==9


def test_disabled(capture):
    c,app,_=capture
    app.state.capture.backend.url=''
    assert c.get(PREFIX+'/health').status_code==503


def test_camera_rejects_bad_auth_and_origin(capture):
    c,_,_=capture
    with pytest.raises(WebSocketDisconnect) as exc:
        with c.websocket_connect(PREFIX+'/'+ID+'/camera',headers={'Origin':'https://foreign.example'}): pass
    assert exc.value.code==1008
    with c.websocket_connect(PREFIX+'/'+ID+'/camera', headers={'Origin':'http://testserver'}) as ws:
        ws.send_json({'api_key':'wrong'})
        with pytest.raises(WebSocketDisconnect) as exc: ws.receive_json()
        assert exc.value.code==1008


@pytest.mark.parametrize('headers', [
    {},
    {'Authorization': 'Bearer wrong'},
    {'Origin': 'http://testserver', 'Authorization': 'Bearer wrong'},
    {'Origin': 'https://foreign.example', 'Authorization': 'Bearer gateway-key'},
])
def test_camera_handshake_rejected(capture, headers):
    c,_,_=capture
    with patch('motion_api.capture.connect') as connect:
        with pytest.raises(WebSocketDisconnect) as exc:
            with c.websocket_connect(PREFIX+'/'+ID+'/camera', headers=headers):
                pass
        assert exc.value.code == 1008
        connect.assert_not_called()


@pytest.mark.parametrize('browser', [False, True])
def test_camera_proxy(capture, browser):
    import asyncio
    c,_,_=capture
    sent=[]
    class Remote:
        async def __aenter__(self):
            self.queue=asyncio.Queue();return self
        async def __aexit__(self,*args): pass
        async def send(self,message):
            sent.append(message)
            await self.queue.put(json.dumps({'type':'ready' if isinstance(message,str) else 'ack'}))
        def __aiter__(self):return self
        async def __anext__(self):return await self.queue.get()
    def connect(url,**kwargs):
        assert url=='ws://capture'+PREFIX+'/'+ID+'/camera'
        return Remote()
    with patch('motion_api.capture.connect',connect):
        headers = {'Origin':'http://testserver'} if browser else {'Authorization':'Bearer gateway-key'}
        with c.websocket_connect(PREFIX+'/'+ID+'/camera',headers=headers) as ws:
            if browser:
                ws.send_json({'api_key':'gateway-key'})
            assert ws.receive_json()=={'type':'ready'}
            ws.send_bytes(b'jpeg')
            assert ws.receive_json()=={'type':'ack'}
    assert json.loads(sent[0])=={'api_key':'backend-key'} and sent[1]==b'jpeg'

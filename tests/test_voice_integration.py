import asyncio
import json
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import FastAPI, Response
from pydantic import BaseModel
from voice_to_vrma.config import Config
from voice_to_vrma.pipeline import Plan
from motion_api import voice

class Generate(BaseModel):
    model: str
    input: str
    duration: float
    steps: int | None
    stream: bool
    response_format: str
    seed: int | None


def request(path, *, plan=None, **fields):
    calls=[]
    async def generate(body):
        calls.append(body)
        return Response(b'glTF', media_type='model/gltf-binary')
    app=FastAPI(); app.include_router(voice.create_voice_router(generate, Generate))
    async def fake_plan(file,duration):
        return plan or Plan('右手を振って','Wave the right hand.',duration or 4,True,{'asr':.1})
    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            with patch.object(voice,'plan_audio',fake_plan):
                return await client.post(path,files={'file':('input.wav',b'abc')},data=fields)
    return asyncio.run(go()),calls


def test_prepare_no_generation():
    r,calls=request('/v1/motions/voice/prepare'); assert r.status_code==200 and r.json()['prompt']=='Wave the right hand.' and not calls


def test_voice_internal_dispatch():
    r,calls=request('/v1/motions/voice',duration='5',steps='4',stream='true'); assert r.status_code==200
    assert len(calls)==1 and calls[0].duration==5 and calls[0].stream and calls[0].steps==4


def test_no_command():
    r,calls=request('/v1/motions/voice',plan=Plan('hello','',4,False,{})); assert r.status_code==422 and not calls


def test_validation():
    r,calls=request('/v1/motions/voice',steps='11'); assert r.status_code==422 and not calls


def test_real_prepare_mock_upstreams(tmp_path, monkeypatch):
    for key, value in {'VOICE_ENABLED':'1', 'ASR_BASE_URL':'https://asr.test/v1',
                       'ASR_API_KEY':'aaa', 'LLM_BASE_URL':'https://llm.test/v1',
                       'LLM_API_KEY':'bbb'}.items():
        monkeypatch.setenv(key, value)
    seen=[]
    def upstream(req):
        seen.append(req.url.path)
        if req.url.path.endswith('transcriptions'):
            assert req.headers['authorization']=='Bearer aaa'
            return httpx.Response(200,json={'text':'右手を振って'})
        assert req.headers['authorization']=='Bearer bbb'
        return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'is_motion':True,'prompt':'Wave the right hand.','duration':3})}}]})
    original=httpx.AsyncClient
    def upstream_client(**kw): return original(transport=httpx.MockTransport(upstream),**kw)
    app=FastAPI()
    async def generate(body): return Response(b'glTF')
    app.include_router(voice.create_voice_router(generate,Generate))
    async def go():
        async with original(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
            with patch.object(voice.httpx,'AsyncClient',upstream_client):
                return await c.post('/v1/motions/voice/prepare',files={'file':('input.wav',b'audio')})
    r=asyncio.run(go()); assert r.status_code==200, r.text
    assert r.json()['duration']==3 and seen==['/v1/audio/transcriptions','/v1/chat/completions']


def test_mcp_audio_limits():
    import pytest
    from fastapi import HTTPException
    for value, code in [("!not base64", 422), ("A" * 1398105, 413)]:
        with pytest.raises(HTTPException) as exc:
            asyncio.run(voice.plan_base64(value, "input.wav"))
        assert exc.value.status_code == code

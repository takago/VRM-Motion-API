import asyncio
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from motion_api import behavior
from motion_api.pose_session import Session
from test_pose_session import sample


def test_plan_validation():
    assert behavior.decision({'action':'wait'})['wait']==5
    for invalid in ({'action':'move'}, {'action':'jump'}, {'action':'wait','wait':float('nan')}, {'action':'move','prompt':'wave','duration':True}):
        with pytest.raises(ValueError):behavior.decision(invalid)


def context():
    s=Session();s.add(sample(0,1));s.add(sample(1,1.05))
    backend=SimpleNamespace(post=AsyncMock(return_value=httpx.Response(200,content=b'glTF motion')))
    ws=SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(backends={'generation':backend})),send_json=AsyncMock())
    b=behavior.Behavior(ws,s,4)
    b.state({'mode':'autonomous','policy':'walk naturally','revision':1,'busy':False})
    return b,backend,ws


def test_motion_with_current_pose_and_completion(monkeypatch):
    async def run():
        b,backend,ws=context()
        planner=AsyncMock(return_value=behavior.decision({'action':'move','goal':'walk','plan':'stop and look','prompt':'walk slowly','duration':3,'wait':4}))
        monkeypatch.setattr(behavior,'plan',planner)
        await b.run(1,'standing still')
        payload=backend.post.call_args.kwargs['json'];assert payload['prompt']=='walk slowly' and 'initialPose' in payload
        event=ws.send_json.call_args.args[0];assert event['type']=='behavior_motion' and event['revision']==1
        b.state({'mode':'autonomous','policy':'walk naturally','revision':1,'busy':True})
        assert b.pending is not None
        b.ack({'id':event['id'],'revision':1,'status':'finished'})
        assert list(b.history)==['walk slowly'] and b.pending is None and b.next_at>time.monotonic()+3
        assert b.plan=='stop and look'
    asyncio.run(run())


def test_interrupt_and_wait(monkeypatch):
    async def run():
        b,backend,ws=context()
        async def interrupted(*_):
            b.state({'mode':'off','policy':'','revision':2,'busy':True})
            return behavior.decision({'action':'move','prompt':'wave'})
        monkeypatch.setattr(behavior,'plan',interrupted)
        await b.run(1,'standing');backend.post.assert_not_called();ws.send_json.assert_not_called()
        b.state({'mode':'recovery','policy':'','revision':3,'busy':False})
        planner=AsyncMock(return_value=behavior.decision({'action':'wait','goal':'standing'}))
        monkeypatch.setattr(behavior,'plan',planner)
        await b.run(3,'standing');backend.post.assert_not_called()
        assert b.next_at>time.monotonic()
    asyncio.run(run())


def test_stale_and_busy_not_eligible():
    b,_,_=context();assert b.eligible(1)
    b.state_at-=2;assert not b.eligible(1)
    b.state({'mode':'autonomous','policy':'walk naturally','revision':1,'busy':True});assert not b.eligible(1)


def test_pose_socket_behavior_round_trip(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from motion_api.pose_session import PoseSessions, router, PATH
    app=FastAPI();app.include_router(router);app.state.auth=b'Bearer key';app.state.poses=PoseSessions()
    class Rec:
        async def post(self,*args,**kwargs):return httpx.Response(200,json={'text':'standing'})
    class Gen:
        async def post(self,*args,**kwargs):return httpx.Response(200,content=b'glTF test')
    app.state.backends={'recognition':Rec(),'generation':Gen()}
    monkeypatch.setattr(behavior,'plan',AsyncMock(return_value=behavior.decision({'action':'move','goal':'greet','prompt':'wave','wait':2})))
    with TestClient(app) as client:
        with client.websocket_connect(PATH,headers={'Authorization':'Bearer key'}) as ws:
            ws.send_json({'type':'start','version':1,'recognize':True,'window':.2,'hop':.2})
            assert 'behavior-v1' in ws.receive_json()['features']
            ws.send_json(sample(0,0));assert ws.receive_json()['type']=='pose_ready'
            ws.send_json({'type':'behavior_state','mode':'autonomous','policy':'greet','revision':1,'busy':False})
            for i in range(1,15):
                ws.send_json(sample(i,i/20));time.sleep(.03)
            for _ in range(20):
                e=ws.receive_json()
                if e['type']=='behavior_motion':break
            else:pytest.fail('No generated motion')
            assert e['prompt']=='wave' and e['revision']==1
            ws.send_json({'type':'behavior_ack','id':e['id'],'revision':1,'status':'finished'})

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
        await b.run(1,'standing');backend.post.assert_not_called();assert all(c.args[0]['type']!='behavior_motion' for c in ws.send_json.call_args_list)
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


def test_slow_recognition_while_idle():
    b,_,_=context()
    b.idle_since=1.0
    b.session.frames[-1]['time']=15.0
    b.caption=(5.0,1.0,'standing still')
    assert b.caption_state() is None
    b.caption=(5.0,.5,'standing still')
    assert b.caption_state()=='recognition'
    b.caption=(5.0,1.0,'standing still')
    b.session.frames[-1]['time']=36.0
    assert b.caption_state()=='stale_recognition'

def test_planning_failure_reports_stage(monkeypatch):
    async def run():
        b,backend,ws=context()
        monkeypatch.setattr(behavior,'plan',AsyncMock(side_effect=ValueError('private detail')))
        await b.run(1,'standing')
        event=ws.send_json.call_args.args[0]
        assert event['type']=='behavior_error' and event['stage']=='planning'
        assert 'private detail' not in event['detail']
        backend.post.assert_not_called()
    asyncio.run(run())


def completion(content, finish_reason='stop'):
    return {'choices': [{'message': {'content': content}, 'finish_reason': finish_reason}]}


@pytest.mark.parametrize('content', [
    '{"action":"move","prompt":"wave","plan":["wave","rest"],"duration":"4","wait":0}',
    '```json\n{"action":"MOVE","prompt":"wave"}\n```',
    '<think>Reasoning with { braces }</think>\nHere is the plan: {"action":"move","prompt":"wave"}',
    [{'type':'text','text':'{"action":"move","prompt":"wave"}'}],
])
def test_real_completion_shapes(content):
    d=behavior.parse_plan_response(completion(content))
    assert d['action']=='move' and d['prompt']=='wave' and 2<=d['wait']<=60


@pytest.mark.parametrize('content,reason', [
    (None,'empty content'), ('plain text','no JSON object'),
    ('{"action":"move"}','Missing motion prompt'),
    ('{"action":"wait"} {"action":"move","prompt":"wave"}','multiple JSON objects'),
    ('{"action":"move","broken": {"action":"wait"}','malformed JSON'),
])
def test_completion_safe_errors(content,reason):
    with pytest.raises(behavior.PlanningError,match=reason):
        behavior.parse_plan_response(completion(content))


def test_plan_http_retry(monkeypatch):
    from motion_api.settings import DEFAULTS
    calls=[]
    def handler(request):
        import json
        calls.append(json.loads(request.content))
        return httpx.Response(200,json=completion('not JSON' if len(calls)==1 else '{"action":"move","prompt":"wave","plan":["wave","rest"],"wait":0}'))
    monkeypatch.setattr(behavior,'current',lambda:{**DEFAULTS,'LLM_BASE_URL':'http://test/v1'})
    monkeypatch.setattr(behavior,'client',lambda *_:httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    async def run():
        app=SimpleNamespace(state=SimpleNamespace(languages=SimpleNamespace(slots=asyncio.Semaphore(1))))
        d=await behavior.plan(app,{'policy':'wave'})
        assert d['prompt']=='wave' and d['plan']=='wave; rest' and d['wait']==2
    asyncio.run(run())
    assert len(calls)==2 and 'no JSON object' in calls[1]['messages'][-1]['content']


def test_planning_diagnostic_is_visible(monkeypatch):
    async def run():
        b,backend,ws=context()
        monkeypatch.setattr(behavior,'plan',AsyncMock(side_effect=behavior.PlanningError('Invalid action (expected move or wait)')))
        await b.run(1,'standing')
        assert ws.send_json.call_args.args[0]['detail']=='Invalid action (expected move or wait)'
        backend.post.assert_not_called()
    asyncio.run(run())

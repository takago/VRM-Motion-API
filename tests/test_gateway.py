import json

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from motion_api.server import app
from motion_api.pose import ARDY_BONES
VALID_POSE={"rotations":{b:[0,0,0,1] for b in ARDY_BONES},"hipsOffset":[0,0,0]}

G = "/v1/motions/generations"
R = "/v1/motions/descriptions"
W = "/v1/motions/realtime"
F = {"file": ("clip.vrma", b"glTF")}
AUTH = {"Authorization": "Bearer local"}


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("MOTION_API_KEY", "local")
    monkeypatch.delenv("MOTION_PUBLIC_BASE_URL", raising=False)
    monkeypatch.setenv("TEXT_TO_VRMA_URL", "http://gen")
    monkeypatch.setenv("VRMA_TO_TEXT_URL", "http://rec")
    monkeypatch.setenv("TEXT_TO_MOTION_API_TOKEN", "g")
    monkeypatch.setenv("VRMA_TO_TEXT_API_KEY", "r")
    with TestClient(app, headers=AUTH) as client:
        yield client


def mock(fn):
    for backend in app.state.backends.values():
        backend.client = httpx.AsyncClient(transport=httpx.MockTransport(fn))


def test_credentials(api):
    assert api.get("/livez", headers={"Authorization": ""}).status_code == 200
    assert api.get("/health", headers={"Authorization": ""}).status_code == 401
    assert (
        api.post(G, headers={"Authorization": "bad"}, content=b"{").status_code == 401
    )
    with pytest.raises(WebSocketDisconnect):
        with api.websocket_connect(W, headers={"Authorization": "bad"}):
            pass


def test_keys_and_list(api):
    def check(r):
        if r.url.host == "gen":
            assert r.headers["Authorization"] == "Bearer g"
            return httpx.Response(200, json=dict(status="ok", engines=["ardy"]))
        assert r.headers["Authorization"] == "Bearer r"
        return httpx.Response(200, json=dict(status="ok", models=["m2t", "m2dt"]))

    mock(check)
    assert [m["id"] for m in api.get("/v1/models").json()["data"]] == [
        "ardy",
        "mg-motionllm-m2t",
        "mg-motionllm-m2dt",
    ]


@pytest.mark.parametrize(
    "body",
    [
        {"steps": 0},
        {"steps": 11},
        {"stream": "true"},
        {"model": "other"},
        {"engine": "codex"},
        {"input": " "},
        {"seed": -1},
    ],
)
def test_invalid(api, body):
    assert api.post(G, json={"input": "a", **body}).status_code == 422


def test_gen(api):
    def handle(r):
        assert r.url.path == "/v1/motions"
        data = json.loads(r.content)
        assert data["planner"] == "none" and data["engine"] == "ardy"
        assert data["steps"] == 4 and data["prompt"] == "wave"
        assert data["initialPose"] == VALID_POSE
        if data["stream"]:
            return httpx.Response(
                200,
                text='{"type":"meta"}\n{"type":"chunk"}\n{"type":"final","vrma_base64":"x"}\n',
            )
        return httpx.Response(200, content=b"glTF123")

    mock(handle)
    args = dict(input="wave", steps=4, initialPose=VALID_POSE)
    assert api.post(G, json=args).content == b"glTF123"
    text = api.post(G, json=dict(args, stream=True)).text
    assert text.count("data: ") == 4 and text.endswith("[DONE]\n\n")


def test_incomplete(api):
    mock(lambda req: httpx.Response(200, text='{"type":"meta"}\n'))
    body = api.post(G, json=dict(input="x", stream=True)).text
    assert '"type": "error"' in body and "[DONE]" not in body


def test_recognition(api):
    def check(r):
        assert b"glTF" in r.content and b"true" in r.content
        if r.url.path.endswith("stream"):
            return httpx.Response(
                200, text='data: {"type":"caption","text":"wave"}\n\ndata: [DONE]\n\n'
            )
        return httpx.Response(200, json=dict(mode="m2dt", text="wave"))

    mock(check)
    fields = {"model": "mg-motionllm-m2dt"}
    assert api.post(R, files=F, data=fields).json()["model"] == fields["model"]
    assert "[DONE]" in api.post(R, files=F, data=dict(fields, stream="true")).text
    assert api.post(R, files={"file": ("x.png", b"bad")}).status_code == 415


def test_faults(api):
    def fail(r):
        if r.url.host == "gen":
            raise httpx.ConnectError("unreachable")
        return httpx.Response(200, json=dict(status="ok", models=["m2t"]))

    mock(fail)
    assert api.get("/health").json()["status"] == "degraded"
    assert api.post(G, json={"input": "a"}).status_code == 503
    app.state.backends["generation"].url = ""
    assert api.get("/health").json()["status"] == "ok"
    assert api.post(G, json={"input": "a"}).status_code == 503
    mock(lambda r: httpx.Response(401, text="private"))
    result = api.post(R, files=F)
    assert result.status_code == 502 and "private" not in result.text


def test_upload_limit(api):
    assert api.post(R, headers={"Content-Length": str(20 * 1024**2)}).status_code == 413


def rpc(api, method, **params):
    r = api.post(
        "/mcp",
        headers={"Accept": "application/json, text/event-stream"},
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
    )
    assert r.status_code == 200, r.text
    return r.json()["result"]


def test_mcp(api, monkeypatch):
    assert api.post("/mcp", headers={"Authorization": ""}).status_code == 401
    assert (
        api.post("/mcp", headers={"Origin": "https://example.org"}).status_code == 403
    )
    init = rpc(
        api,
        "initialize",
        protocolVersion="2025-06-18",
        capabilities={},
        clientInfo={"name": "test", "version": "1"},
    )
    assert "tools" in init["capabilities"]
    assert {t["name"] for t in rpc(api, "tools/list")["tools"]} == {
        "motion_status",
        "generate_motion",
        "generate_motion_from_voice",
        "describe_motion",
        "capture_sources",
        "start_capture",
        "capture_status",
        "stop_capture",
        "download_capture",
    }

    def handle(r):
        if r.url.path == "/health":
            return httpx.Response(
                200,
                json={"status": "ok", "engines": ["ardy"]}
                if r.url.host == "gen"
                else {"status": "ok", "models": ["m2t"]},
            )
        if r.url.host == "gen":
            data = json.loads(r.content)
            assert (
                data["prompt"] == "wave" and data["steps"] == 5 and data["seed"] == 123
            )
            return httpx.Response(200, content=b"glTFtest")
        assert b"glTFtest" in r.content
        return httpx.Response(200, json={"mode": "m2t", "text": "wave"})

    mock(handle)

    def call(name, **args):
        return rpc(api, "tools/call", name=name, arguments=args)

    assert call("motion_status")["structuredContent"]["status"] == "ok"
    assert call("generate_motion", prompt="wave", steps=11)["isError"]
    result = call("generate_motion", prompt="wave", steps=5, seed=123)
    assert not result["isError"], result
    info = result["structuredContent"]
    assert (
        api.get(info["download_url"], headers={"Authorization": ""}).content
        == b"glTFtest"
    )
    assert api.get(info["download_path"]).content == b"glTFtest"
    assert (
        api.get(info["download_path"], headers={"Authorization": ""}).status_code == 401
    )
    assert (
        call("describe_motion", motion_id=info["motion_id"])["structuredContent"][
            "text"
        ]
        == "wave"
    )
    assert call("describe_motion", motion_id="missing")["isError"]
    from motion_api import voice
    from voice_to_vrma.pipeline import Plan

    async def fake_voice(audio_base64, filename, duration):
        assert audio_base64 == "YXVkaW8=" and filename == "input.wav"
        return Plan("手を振って", "wave", duration or 4, True, {})

    monkeypatch.setattr(voice, "plan_base64", fake_voice)
    result = call("generate_motion_from_voice", audio_base64="YXVkaW8=", steps=5, seed=123)
    assert not result["isError"], result
    info = result["structuredContent"]
    assert info["prompt"] == "wave" and info["is_motion"]
    assert api.get(info["download_url"], headers={"Authorization": ""}).content == b"glTFtest"



def test_motion_files(api, monkeypatch):
    from motion_api import mcp_api

    path = "/v1/motions/files"
    assert api.post(path, files={"file": ("bad.vrma", b"bad")}).status_code == 415
    assert api.post(path, files=F, headers={"Authorization": ""}).status_code == 401
    urls = [api.post(path, files=F).json()["download_path"] for _ in range(9)]
    assert api.get(urls[0]).status_code == 404
    assert api.get(urls[-1]).content == b"glTF"
    monkeypatch.setattr(
        mcp_api, "time", type("Clock", (), {"monotonic": lambda: float("inf")})
    )
    assert api.get(urls[-1]).status_code == 404


def test_signed_download(api, monkeypatch):
    from motion_api import mcp_api
    from unittest.mock import Mock

    anon = {"Authorization": ""}
    clock = Mock()
    clock.time.return_value = 1800000000
    clock.monotonic.return_value = 100
    monkeypatch.setattr(mcp_api, "time", clock)
    path = "/v1/motions/files"
    obj = api.post(path, files=F, headers={"Host": "evil.invalid"}).json()
    url = obj["download_url"]
    assert url.startswith(
        "http://127.0.0.1:28003" + obj["download_path"] + "?expires=1800000600&sig="
    )
    assert obj["expires_in"] == 600
    response = api.get(url, headers=anon)
    assert response.content == b"glTF"
    assert "attachment" in response.headers["content-disposition"]
    other = api.post(path, files=F).json()
    for bad in (
        url[:-1] + "x",
        url.replace("1800000600", "1800000601"),
        url.replace(obj["motion_id"], other["motion_id"]),
        url + "&sig=bad",
        "/health?" + url.split("?")[1],
    ):
        assert api.get(bad, headers=anon).status_code == 401
    assert api.post(url, headers=anon).status_code == 401
    clock.time.return_value += 600
    assert api.get(url, headers=anon).status_code == 401
    assert api.get(obj["download_path"]).status_code == 200


def test_public_base(monkeypatch):
    monkeypatch.setenv("MOTION_API_KEY", "local")
    monkeypatch.setenv("MOTION_PUBLIC_BASE_URL", "https://example.org/motion/")
    with TestClient(app, headers=AUTH) as client:
        info = client.post("/v1/motions/files", files=F).json()
        assert info["download_url"].startswith(
            "https://example.org/motion/v1/motions/files/"
        )


def test_voice_gateway(api, monkeypatch, tmp_path):
    from motion_api import voice
    from voice_to_vrma.pipeline import Plan
    monkeypatch.setenv("VOICE_ENABLED", "0")
    path = "/v1/motions/voice"
    files = {"file": ("test.wav", b"audio")}
    assert api.get(path + "/status").json() == {"configured": False}
    assert api.post(path, files=files).status_code == 503
    assert api.post(path, files=files, headers={"Authorization": ""}).status_code == 401
    async def fake_plan(file, duration):
        return Plan("右手を振って", "Wave right hand.", duration or 4, True, {})
    monkeypatch.setattr(voice, "plan_audio", fake_plan)
    def handle(req):
        data = json.loads(req.content)
        assert data["prompt"] == "Wave right hand."
        assert data["duration"] == 4
        return httpx.Response(200, content=b"glTFtest")
    mock(handle)
    assert api.post(path, files=files).content == b"glTFtest"
    assert api.post(path + "/prepare", files=files).json()["prompt"] == "Wave right hand."

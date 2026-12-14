import json

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from motion_api.server import app

G = "/v1/motions/generations"
R = "/v1/motions/descriptions"
W = "/v1/motions/realtime"
F = {"file": ("clip.vrma", b"glTF")}
AUTH = {"Authorization": "Bearer local"}


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("MOTION_API_KEY", "local")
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
        assert data["initialPose"] == {"a": 1}
        if data["stream"]:
            return httpx.Response(
                200,
                text='{"type":"meta"}\n{"type":"chunk"}\n{"type":"final","vrma_base64":"x"}\n',
            )
        return httpx.Response(200, content=b"glTF123")

    mock(handle)
    args = dict(input="wave", steps=4, initialPose={"a": 1})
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

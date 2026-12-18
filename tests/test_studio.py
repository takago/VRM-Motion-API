import json
import struct

from fastapi.testclient import TestClient

from motion_api.server import app


def test_studio_permissions(monkeypatch):
    monkeypatch.setenv("MOTION_API_KEY", "unit-test-only-secret")
    with TestClient(app) as client:
        home = client.get("/")
        assert home.status_code == 200
        assert "VRM Motion Engine WebConsole" in home.text
        assert "frame-ancestors 'none'" in home.headers["content-security-policy"]
        for url in ("/", "/ui/style.css", "/ui/app.js", "/ui/NOTICE.txt"):
            response = client.get(url)
            assert response.status_code == 200
            assert "unit-test-only-secret" not in response.text
        assert client.get("/ui/%2e%2e/server.py").status_code != 200
        assert client.get("/health").status_code == 401
        assert (
            client.post("/v1/motions/generations", json={"input": "wave"}).status_code
            == 401
        )
        assert client.post("/v1/motions/descriptions").status_code == 401


def test_sample_formats(monkeypatch):
    monkeypatch.setenv("MOTION_API_KEY", "unit-test-only-secret")
    with TestClient(app) as client:
        for file, extension in [
            ("milo.vrm", "VRMC_vrm"),
            ("wave.vrma", "VRMC_vrm_animation"),
        ]:
            data = client.get("/ui/" + file).content
            magic, version, total, length, kind = struct.unpack_from("<4sIII4s", data)
            assert (magic, version, total, kind) == (b"glTF", 2, len(data), b"JSON")
            doc = json.loads(data[20 : 20 + length])
            bones = doc["extensions"][extension]["humanoid"]["humanBones"]
            assert all(
                0 <= bones[k]["node"] < len(doc["nodes"])
                for k in ("hips", "head", "rightUpperArm", "rightHand")
            )

"""Authenticated round-trip test. Calls real backends in a deployment."""

import base64
import json
import os

import httpx
from websockets.sync.client import connect


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def stream(response):
    response.raise_for_status()
    for line in response.iter_lines():
        if line == "data: [DONE]":
            return
        if line.startswith("data: "):
            event = json.loads(line[6:])
            require(event.get("type") != "error", str(event)[:200])
            yield event
    raise RuntimeError("Stream missing [DONE]")


def main():
    url = "http://127.0.0.1:28003"
    headers = {"Authorization": "Bearer " + os.environ["MOTION_API_KEY"]}
    with httpx.Client(base_url=url, headers=headers, timeout=600, trust_env=False) as c:
        print(c.get("/health").raise_for_status().json(), flush=True)
        models = {
            x["id"] for x in c.get("/v1/models").raise_for_status().json()["data"]
        }
        require(
            "ardy" in models and any(m.startswith("mg-motionllm-") for m in models),
            "Both backends are required",
        )
        model = (
            "mg-motionllm-m2t" if "mg-motionllm-m2t" in models else "mg-motionllm-m2dt"
        )
        payload = dict(input="Wave the right hand", duration=4, steps=4, seed=42)
        clip = (
            c.post("/v1/motions/generations", json=payload).raise_for_status().content
        )
        require(clip.startswith(b"glTF"), "Expected VRMA")
        print("Generated", len(clip), "bytes", flush=True)
        with c.stream(
            "POST", "/v1/motions/generations", json=dict(payload, stream=True)
        ) as r:
            kinds = []
            for event in stream(r):
                kinds.append(event["type"])
                if event["type"] == "final":
                    require(
                        base64.b64decode(event["vrma_base64"]).startswith(b"glTF"),
                        "Invalid final",
                    )
            require(
                kinds[0] == "meta" and "chunk" in kinds and kinds[-1] == "final",
                "Missing generation events",
            )
            print("Generation SSE", kinds, flush=True)
        files = {"file": ("motion.vrma", clip)}
        path = "/v1/motions/descriptions"
        desc = (
            c.post(path, files=files, data={"model": model}).raise_for_status().json()
        )
        require(desc["text"], "Missing text")
        print(desc["text"][:200], flush=True)
        with c.stream(
            "POST", path, files=files, data={"model": model, "stream": "true"}
        ) as r:
            rows = list(stream(r))
            require(
                rows and all(x["type"] == "caption" for x in rows), "Missing captions"
            )
        with connect(
            "ws://127.0.0.1:28003/v1/motions/realtime?policy=all&model=" + model,
            additional_headers=headers,
            proxy=None,
        ) as ws:
            require(
                json.loads(ws.recv(timeout=20))["type"] == "ready",
                "WebSocket not ready",
            )
            ws.send(clip)
            ws.send('{"type":"end"}')
            for row in rows:
                event = json.loads(ws.recv(timeout=600))
                require(
                    event["type"] == "caption" and event["end"] == row["end"],
                    "Window mismatch",
                )
            require(json.loads(ws.recv(timeout=600))["type"] == "done", "Missing done")
        print("REST, SSE and WebSocket OK")


if __name__ == "__main__":
    main()

# Autonomous behavior (v0.13.0, development)

Use the existing authenticated `/v1/motions/poses/realtime` WebSocket. No new model or backend is needed. The existing LLM settings are now called Motion LLM. An autonomous session needs a configured Motion LLM and VRMA-to-Text. Session state is ephemeral; the server does not execute tools or navigate real environments. A stopped/disconnected client is not sent new motion. The planner may choose to wait.

After a `start` handshake with `version: 1` and `recognize: true`, look for `behavior-v1` in `ready.features`. Older clients do not have to send behavior events. Send pose frames normally, and send the following control message at changes and about every 400 ms:

```json
{"type":"behavior_state","mode":"autonomous","policy":"散歩していて","revision":1,"busy":false}
```

`mode` is `off` (default), `recovery` or `autonomous`. A blank autonomous policy uses `BEHAVIOR_DEFAULT_POLICY` from the admin UI. `busy` means the renderer/user is not available for a new motion. Increment revision on a user interruption, policy/mode change or model change; discard any result with a stale revision. `recovery` uses only the observed caption and a standing-recovery policy; there is no added posture classifier. The recognition window must be within the idle period. In-flight generation is cancelled or discarded when control changes. Cancellation does not guarantee that an upstream inference server immediately stops its GPU computation.

The server returns `behavior_motion` with `id`, `revision`, `goal`, `prompt`, and `vrma` (base64 GLB, maximum decoded size 8 MiB). Validate it, load it only when the same session/revision is still available, play once, and send a `behavior_ack` with `id`, `revision` and `status` (`finished`, `stopped` or `rejected`). Report busy during loading/playback. The next decision uses a new observation, goal, plan and bounded history. `behavior_error` signals a planning/generation failure. Never execute arbitrary text as code. Real navigation, collision and display boundaries are client responsibilities; this protocol does not provide navigation coordinates or environment perception.

Motion Studio: connect and load a VRM; select the behavior mode and apply a policy. This enables recognition and pauses manual playback. Manual Studio actions switch behavior off. Backend failures and ambiguous captions may cause waiting. The Studio controls require rebuilding the bundled UI (`make build-ui`).

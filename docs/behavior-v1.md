# Autonomous behavior (v0.13.0, development)

Use the existing authenticated `/v1/motions/poses/realtime` WebSocket. No new model or backend is needed. The existing LLM settings are now called Motion LLM. An autonomous session needs a configured Motion LLM and VRMA-to-Text. Session state is ephemeral; the server does not execute tools or navigate real environments. A stopped/disconnected client is not sent new motion. The planner may choose to wait.

After a `start` handshake with `version: 1` and `recognize: true`, look for `behavior-v1` in `ready.features`. Older clients do not have to send behavior events. Send pose frames normally, and send the following control message at changes and about every 400 ms:

```json
{"type":"behavior_state","mode":"autonomous","policy":"散歩していて","revision":1,"busy":false}
```

`mode` is `off` (default), `recovery` or `autonomous`. A blank autonomous policy uses `BEHAVIOR_DEFAULT_POLICY` from the admin UI. `busy` means the renderer/user is not available for a new motion. Increment revision on a user interruption, policy/mode change or model change; discard any result with a stale revision. `recovery` uses only the observed caption and a standing-recovery policy; there is no added posture classifier. The recognition window must be within the idle period. In-flight generation is cancelled or discarded when control changes. Cancellation does not guarantee that an upstream inference server immediately stops its GPU computation.

The server returns `behavior_motion` with `id`, `revision`, `goal`, `prompt`, and `vrma` (base64 GLB, maximum decoded size 8 MiB). Validate it, load it only when the same session/revision is still available, play once, and send a `behavior_ack` with `id`, `revision` and `status` (`finished`, `stopped` or `rejected`). Report busy during loading/playback. The next decision uses a new observation, goal, plan and bounded history. `behavior_error` signals a planning/generation failure. Never execute arbitrary text as code. Real navigation, collision and display boundaries are client responsibilities; this protocol does not provide navigation coordinates or environment perception.

VRM Motion Engine WebConsole: connect and load a VRM; select the behavior mode and apply a policy. This enables recognition and pauses manual playback. Manual WebConsole actions switch behavior off. Backend failures and ambiguous captions may cause waiting. The WebConsole controls require rebuilding the bundled UI (`make build-ui`).


## v0.14.0 — pipelined autonomous behavior

The `behavior-prefetch-v1` feature extends the existing protocol. Clients may send `playing_id` (the ID of the current Engine-owned motion, or null) in `behavior_state`. The Engine may prepare at most one upcoming clip while that ID is active. It does not send the next clip until the previous completion ACK and fresh idle pose arrive. Older clients still work without prefetch. A user interruption increments `revision` and discards the prepared clip and short-term plan.

The planner can return up to three additional steps under the same goal. Moves may use zero post-motion wait. The Engine requests ARDY JSON specs and converts them using the existing `/v1/vrma` endpoint; canonical endpoint rotations and hip height are used as the next initial condition. Horizontal translation is omitted per the pose-wire contract. If the actual boundary pose diverges, the clip is discarded and regenerated from the actual pose. Recovery still requires a fresh idle recognition window and does not prefetch. Intentional pauses remain supported.

`behavior_status` adds `current_prompt`, `next_prompt`, `goal`, `queued_steps` and `metrics` (recognition, planning, generation and server ACK-to-next-send gap in seconds), plus `prefetch_planning`, `prefetch_generation`, `prefetched`, `reconditioning` stages. The gap does not measure network/decoding/render time. Continuous motion is not guaranteed if inference is slower than playback or the actual pose differs.

## v0.14.1 — prerequisite posture checkpoints

Every new autonomous LLM decision must report `posture_status`: `ready` (the observed posture permits the requested action), `transition` (a prerequisite posture change is required), or `uncertain` (wait). A missing or invalid assessment triggers the existing bounded correction retry. A transition is a single motion with `verify_after: true`; an additional plan step can also specify that flag. Do not combine standing up with ordinary upright dancing or walking. Explicit seated or floor activities do not require standing.

A checkpoint cancels the remaining short-term plan and suspends prefetch. After playback completion, the planner waits for an idle recognition window entirely after the completion boundary, then receives `verification_required` with the previous motion prompt. The next plan must assess the actual observation rather than assume the transition succeeded. If a checkpoint is discovered during prefetch, first replan from the actual pose after the current clip. Ordinary compatible motion steps retain the v0.14.0 pipeline. No client or WebSocket schema changes are necessary. This is semantic verification based on VRMA-to-Text and Motion LLM, not an independent posture classifier; incorrect captions or planning assessments can still cause errors, and transition verification adds recognition latency.

## v0.14.2 — relaxed normal planning and diagnostics

Normal planning accepts legacy decisions without `posture_status`; the field remains required after a prerequisite checkpoint. Missing posture words alone should not trigger waiting. Explicit uncertainty retries after at most three seconds; intentional pauses are unchanged. Session setup, stage changes, decision enums and recognition error types are logged without prompts or credentials. Semantic verification is still dependent on model accuracy.

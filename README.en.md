# VRM-Motion-Engine

**Formerly known as VRM-Motion-API.**

The project has been renamed to VRM-Motion-Engine to reflect its expanded capabilities, including endless motion generation, motion recognition, and real-time motion capture. Existing API compatibility is maintained.

**An open-source motion engine bringing expressive body movements to VRM avatars.**

VRM-Motion-Engine is the motion engine powering [FusionVRM](https://github.com/takago/FusionVRM), an autonomous AI character system.

It enables endless motion generation, keeping avatars moving by continuously generating new animations. It also supports text-to-motion, voice-to-motion, real-time video motion capture, and motion-to-text.

Designed as a general-purpose motion engine, it can be integrated into games, Unity, web applications, and AI agents beyond FusionVRM.

With REST API, MCP, real-time streaming, and Docker support, you can quickly get started and explore its capabilities using the included VRM Motion Engine WebConsole.

[日本語](README.md) · [Releases](https://github.com/takago/VRM-Motion-Engine/releases)

| Task | Backend |
|---|---|
| Text → VRMA | [text-to-vrma](https://github.com/takago/text-to-vrma) |
| Spoken command → VRMA | [voice-to-vrma](https://github.com/takago/voice-to-vrma) |
| Video → VRMA | [video-to-vrma](https://github.com/takago/video-to-vrma) |
| VRMA → text | [vrma-to-text](https://github.com/takago/vrma-to-text) |

## Endless Motion Generation

Keep VRM avatars moving indefinitely by continuously generating new motions while playing the current animation.

Unlike looping prerecorded animations, VRM-Motion-Engine enables an ongoing sequence of newly generated motions, making it suitable for autonomous AI characters, interactive avatars, and games.

Try this feature directly in the included VRM Motion Engine WebConsole using its automatic continuous generation mode.

## Quick start

Requirements: Linux x86_64, Git, Make, OpenSSL, Python 3, Docker Engine and Docker Compose v2.30+. Generation and capture require an NVIDIA GPU, compatible driver and [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html). Recognition supports CPU execution.

```bash
git clone --recurse-submodules https://github.com/takago/VRM-Motion-Engine.git
cd VRM-Motion-Engine
make init
```

`make init` creates `.env` with a generated API key and creates the model directory. No configuration edits are needed for the default GPU 0 setup, including capture.

```bash
make config
make up-all
```

Generation and capture use GPU 0 by default; recognition uses the CPU. The first run builds images and downloads models. If GPU memory is limited, start only the services you need.

| Start | Command |
|---|---|
| API and bundled animation demo (no GPU) | `make up-api` |
| Text generation | `make up-generation` |
| Recognition (CPU) | `make up-recognition` |
| Motion capture | `make up-capture` |
| Generation and recognition (capture too if VIDEO_ENABLED=1) | `make up` |
| Generation, recognition and capture | `make up-all` |
| All three, recognition on GPU | `make up-all GPU=1` |

Set `VIDEO_ENABLED=1` or `0` in `.env` to enable or disable capture for `make up`. The explicit `make up-all` and `make up-capture` targets enable video and start the local capture service. Run `make down` before reducing the set of running services. See [setup](docs/setup.md) for GPU selection and external servers (Japanese).

## Try VRM Motion Engine WebConsole

Open **[http://127.0.0.1:28003/](http://127.0.0.1:28003/)**. The bundled Milo avatar and waving animation can be played without an API key. For AI features, retrieve your key and enter it in the API connection dialog:

```bash
sed -n 's/^MOTION_API_KEY=//p' .env
```

Generate: enter `Wave your right hand.` and generate/play. Recognize: select M2T and analyze the current VRMA. Capture: open the Capture tab, select Camera, start and grant camera access. Stop, load the recorded VRMA into the player, and save or analyze it.

For a remote server, run `ssh -N -L 28003:127.0.0.1:28003 user@server` on your local computer and open the same URL. Browser camera and microphone access require localhost or HTTPS.

![VRM Motion Engine WebConsole (generation and recognition view)](docs/motion-studio.png)

*Screenshot shows the previous UI name.*

## Optional: spoken commands

Set your OpenAI-compatible ASR and LLM endpoints in `.env`. Replace the example values with actual endpoints, keys and model names.

```dotenv
VOICE_ENABLED=1
ASR_BASE_URL=https://asr.example.org/v1
ASR_API_KEY=your-asr-key
ASR_MODEL=whisper
LLM_BASE_URL=https://llm.example.org/v1
LLM_API_KEY=your-llm-key
LLM_MODEL=gemma4
```

```bash
make config
make up-generation
```

Turn the microphone on once in VRM Motion Engine WebConsole and issue successive spoken commands with automatic Silero VAD endpoint detection, or upload an audio file. Spoken commands require the generation backend.

## API and maintenance

- REST: `/v1/motions/generations`, `/v1/motions/descriptions`, `/v1/motions/voice`, `/v1/motions/captures` (project-specific extensions).
- MCP: `/mcp` (Streamable HTTP). Both use `Authorization: Bearer <MOTION_API_KEY>`.
- `make status`, `make logs`, `make down` (keeps models), `make update` (updates Git and submodules).
- Partial updates preserve running sibling services: `make up-api` updates only the API; `make up-generation` / `make up-recognition` update only the selected backend (starting the API too if it is not running). `make up-capture` updates the API and capture to enable video. API-only updates preserve an already enabled and running local capture deployment; explicitly use `VIDEO_ENABLED=0 make up-api` to disable it (also change any managed override). Use `make up-all GPU=1` to start the full GPU deployment.
- Make uses the physical checkout as the Compose project directory, including when accessed through a symlink. Keep a custom existing project name by setting `COMPOSE_PROJECT_NAME` in `.env` (check `docker compose ls` first).
- For an existing installation, preserve `.env`, run `make update`, set any new configuration and rerun the desired start command.

## Documentation

Detailed guides are currently in Japanese: [Setup and troubleshooting](docs/setup.md), [VRM Motion Engine WebConsole](docs/studio.md), [Capture](CAPTURE.md), [Voice](docs/voice.md), [REST API and MCP](docs/api.md), [Development](docs/development.md).

Third-party models and dependencies retain their own licenses. The default capture model is InstantHMR `medium-commercial`. See the backend repositories and the [WebUI NOTICE](motion_api/ui/NOTICE.txt).

## v0.11.0: shared pose sessions (development)

Clients can publish actual avatar poses over `WS /v1/motions/poses/realtime`. Generation and capture can reference the latest live pose with `session_id`; explicit `initialPose` takes precedence. Optional continuous captioning uses pose history directly without serializing VRMA files. See [protocol v1](docs/pose-stream-v1.md). Existing file APIs remain available.

## v0.12.0 — managed settings and multilingual motion

The new Settings link in VRM Motion Engine WebConsole manages shared LLM/ASR, languages, backend connections, and motion defaults. Set a separate `MOTION_ADMIN_KEY` (never reuse the motion key). Settings are stored in a private persistent volume; read responses never return API keys. Use HTTPS or localhost. Set `OUTPUT_LANGUAGE=ja` or another supported language, and configure an OpenAI-compatible LLM. Request language overrides take precedence. The Engine translates model-facing prompts and user-facing captions; standalone model APIs remain compatible. Model startup settings are exported via host-side `make apply-settings` and applied on the next normal Compose deployment, without exposing the Docker socket. See the Japanese README for setup details.

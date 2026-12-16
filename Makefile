COMPOSE = docker compose -f compose.yaml $(if $(filter 1,$(GPU)),-f compose.gpu.yaml)
ALL = $(COMPOSE) --profile generation --profile recognition
CAPTURE = $(COMPOSE) --profile capture
EVERY = $(ALL) --profile capture
.PHONY: init modules voice-module register-voice up up-api up-generation up-recognition down logs status test update config
init:
	sh docker-init.sh
register-voice:
	sh tools/register-voice-submodule.sh
voice-module:
	@# A source ZIP cannot store a Git gitlink; fail with a useful migration hint.
	@git ls-files --stage -- backends/voice-to-vrma | grep -q '^160000 ' || { echo "Missing voice-to-vrma gitlink: run make register-voice in a Git clone." >&2; exit 1; }
	git submodule update --init --recursive -- backends/voice-to-vrma
	@test -f backends/voice-to-vrma/pyproject.toml
modules: voice-module
	git submodule update --init --recursive
up: modules
	$(ALL) up -d --build
up-api: voice-module
	$(COMPOSE) up -d --build motion-api
up-generation: voice-module
	git submodule update --init backends/text-to-vrma
	$(COMPOSE) --profile generation up -d --build
up-recognition: voice-module
	git submodule update --init backends/vrma-to-text
	$(COMPOSE) --profile recognition up -d --build
capture-module:
	@git ls-files --stage -- backends/video-to-vrma | grep -q '^160000 ' || { echo "Missing video-to-vrma gitlink; register the v0.1.3 submodule first." >&2; exit 1; }
	git submodule update --init --recursive -- backends/video-to-vrma
	@test -f backends/video-to-vrma/Dockerfile
capture-config:
	@$(CAPTURE) config --format json | python3 -c 'import json,sys; e=json.load(sys.stdin)["services"]["motion-api"]["environment"]; sys.exit(0 if e.get("VIDEO_TO_VRMA_URL") else "Set VIDEO_TO_VRMA_URL=http://video-to-vrma:28004 in .env")'
up-capture: voice-module capture-module capture-config
	$(CAPTURE) up -d --build motion-api video-to-vrma
up-all: modules capture-module capture-config
	$(EVERY) up -d --build
down:
	$(EVERY) down
logs:
	$(EVERY) logs -f
status:
	$(EVERY) ps
config:
	$(EVERY) config -q
	$(EVERY) config --format json | python3 motion_api/voice_env.py
test:
	$(COMPOSE) exec -T motion-api python -m motion_api.smoke
update:
	git pull --ff-only
	git submodule sync --recursive
	git submodule update --init --recursive

.PHONY: test-mcp
test-mcp:
	$(COMPOSE) exec -T motion-api python -m motion_api.mcp_smoke

.PHONY: capture-module capture-config up-capture up-all

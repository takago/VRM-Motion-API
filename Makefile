COMPOSE = docker compose -f compose.yaml $(if $(filter 1,$(GPU)),-f compose.gpu.yaml)
ALL = $(COMPOSE) --profile generation --profile recognition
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
down:
	$(ALL) down
logs:
	$(ALL) logs -f
status:
	$(ALL) ps
config:
	$(ALL) config -q
	$(ALL) config --format json | python3 motion_api/voice_env.py
test:
	$(COMPOSE) exec -T motion-api python -m motion_api.smoke
update:
	git pull --ff-only
	git submodule sync --recursive
	git submodule update --init --recursive

.PHONY: test-mcp
test-mcp:
	$(COMPOSE) exec -T motion-api python -m motion_api.mcp_smoke

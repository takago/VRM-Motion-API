COMPOSE = docker compose -f compose.yaml $(if $(filter 1,$(GPU)),-f compose.gpu.yaml)
ALL = $(COMPOSE) --profile generation --profile recognition
.PHONY: init modules up up-api up-generation up-recognition down logs status test update config
init:
	sh docker-init.sh
modules:
	git submodule update --init --recursive
up: modules
	$(ALL) up -d --build
up-api:
	$(COMPOSE) up -d --build motion-api
up-generation:
	git submodule update --init backends/text-to-vrma
	$(COMPOSE) --profile generation up -d --build
up-recognition:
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
test:
	$(COMPOSE) exec -T motion-api python -m motion_api.smoke
update:
	git pull --ff-only
	git submodule sync --recursive
	git submodule update --init --recursive

.PHONY: test-mcp
test-mcp:
	$(COMPOSE) exec -T motion-api python -m motion_api.mcp_smoke

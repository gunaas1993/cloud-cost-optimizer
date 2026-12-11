SHELL := /bin/bash

BACKEND := backend
FRONTEND := frontend
UV_RUN := uv run --project $(BACKEND)

.PHONY: install dev test lint fmt samples gen-api docker-up smoke

## Install backend and dashboard dependencies
install:
	cd $(BACKEND) && uv sync
	cd $(FRONTEND) && npm ci

## Run the API on port 8000 and the dashboard on port 5173
dev:
	@trap 'kill 0' EXIT INT TERM; \
	(cd $(BACKEND) && uv run uvicorn app.main:app --reload --port 8000) & \
	(cd $(FRONTEND) && npm run dev) & \
	wait

## Backend and frontend tests
test:
	cd $(BACKEND) && uv run pytest
	cd $(FRONTEND) && npm test

## Ruff, oxlint, and the TypeScript type check
lint:
	cd $(BACKEND) && uv run ruff check . ../scripts && uv run ruff format --check . ../scripts
	cd $(FRONTEND) && npm run lint && npm run typecheck

## Apply Ruff fixes and formatting, and oxlint fixes
fmt:
	cd $(BACKEND) && uv run ruff check --fix . ../scripts && uv run ruff format . ../scripts
	cd $(FRONTEND) && npm run lint -- --fix

## Regenerate samples/
samples:
	@test -f scripts/generate_samples.py || { echo "samples: arrives in task T1.3"; exit 1; }
	$(UV_RUN) python scripts/generate_samples.py

## Export docs/openapi.json and regenerate frontend/src/api/schema.d.ts
OPENAPI_TS := $(FRONTEND)/tools/openapi-typescript
gen-api:
	$(UV_RUN) python scripts/export_openapi.py
	@test -d $(OPENAPI_TS)/node_modules || npm ci --prefix $(OPENAPI_TS) --no-audit --no-fund
	$(OPENAPI_TS)/node_modules/.bin/openapi-typescript docs/openapi.json -o $(FRONTEND)/src/api/schema.d.ts

## Start the app and PostgreSQL with Docker Compose
docker-up:
	@test -f docker-compose.yml || { echo "docker-up: arrives in task T7.1"; exit 1; }
	docker compose up --build -d

## Start the containers and check health, demo seed, and summary
smoke:
	@test -f scripts/smoke.sh || { echo "smoke: arrives in task T7.1"; exit 1; }
	bash scripts/smoke.sh

# ViDub: lệnh thường dùng (Thiết kế hệ thống: Thư mục dữ liệu và repo, Triển khai). `make help` để xem danh sách.
#
# Mọi lệnh chạy trên máy chủ đều nạp scripts/dev-env.sh trước (cache, venv, dữ liệu trong repo; cổng; .env).
# Lệnh Docker chọn bộ file compose theo STACK:
#   STACK=local  máy dev này: venv adapter và cache model trên /data_hdd, không dựng image worker-gpu (mặc định khi
#                có .venvs/core)
#   STACK=gpu    máy demo có GPU: image worker-gpu (CUDA, mọi venv), nginx cổng 80
#   STACK=dev    máy không GPU: uvicorn --reload, DUB_PROFILE=dev
#   STACK=base   chỉ docker-compose.yml
#
# Ví dụ:
#   make test                                   # dubcore, server, web
#   make dub VIDEO=data/samples/sample_en_01/source.mp4 PROFILE=dev
#   make dub VIDEO=phim.mp4 PROFILE=gpu12 TTS=f5tts_vi LANG_SRC=zh
#   make up STACK=gpu && make seed-docker STACK=gpu
#   make backup && make restore BACKUP_DATE=20261011

SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help
.ONESHELL:

ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
ENV := source $(ROOT)/scripts/dev-env.sh &&
PY := $(ROOT)/.venvs/core/bin/python
GPU_LOCK := $(ROOT)/.cache/gpu.lock
# Khâu GPU chỉ chạy khi GPU còn trống ít nhất ngần này MiB (GPU máy dev dùng chung với dịch vụ khác).
GPU_MIN_FREE_MB ?= 9000

STACK ?= $(if $(wildcard $(ROOT)/.venvs/core/bin/python),local,base)
COMPOSE_FILES_base  := -f docker-compose.yml
COMPOSE_FILES_local := -f docker-compose.yml -f docker-compose.local.yml
COMPOSE_FILES_gpu   := -f docker-compose.yml -f docker-compose.gpu.yml
COMPOSE_FILES_dev   := -f docker-compose.yml -f docker-compose.dev.yml
COMPOSE_FILES := $(COMPOSE_FILES_$(STACK))
COMPOSE := cd $(ROOT) && docker compose $(COMPOSE_FILES)

# Tham số của các lệnh
VIDEO ?=
PROFILE ?= dev
TTS ?=
TRANSLATE ?=
LANG_SRC ?= auto
ENVS ?=
MODELS_ARGS ?= $(if $(filter local,$(STACK)),--link,)
SUITE ?= default
PRESETS ?= indextts2_vi,f5tts_vi,vixtts
BACKUP_DATE ?=
SEED_ARGS ?=
SERVER_TEST_DB ?= dub_test

.PHONY: help dev dev-host up down build logs ps test test-dubcore test-server test-web lint envs models seed \
	seed-docker demo backup restore bench diagrams trace-api gen-api dub compose-check up-attached \
	pm2-start pm2-stop pm2-status pm2-logs

help: ## Danh sách lệnh
	@grep -hE '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'
	echo "  STACK=$(STACK) (local | gpu | dev | base), PROFILE=$(PROFILE)"

# ---------------------------------------------------------------------------------------------------- chạy
dev: ## Máy không GPU: postgres, redis, api (--reload), worker-cpu, worker-gpu (CPU, profile dev) trong Docker
	$(MAKE) --no-print-directory STACK=dev up-attached

up-attached:
	$(ENV) $(COMPOSE) up

dev-host: ## Máy dev này, không Docker: api --reload, hai worker Celery, Vite; Ctrl-C dừng tất cả
	$(ENV) cd $(ROOT)
	trap 'kill 0' INT TERM EXIT
	(cd server && uvicorn app.main:app --reload --host 127.0.0.1 --port "$$DUB_API_PORT") &
	(cd server && python -m app.worker --queues cpu) &
	(cd server && python -m app.worker --queues gpu_interactive,gpu) &
	(cd web && npm run dev -- --port "$$DUB_WEB_PORT") &
	wait

pm2-start: ## Máy dev này, không Docker, chạy nền bằng PM2: api, hai worker Celery, Vite (ecosystem.config.cjs)
	mkdir -p $(ROOT)/.local/logs/pm2
	cd $(ROOT) && pm2 startOrReload ecosystem.config.cjs
	pm2 ls | grep -E 'vidub-|name' || true

pm2-stop: ## Dừng và gỡ các tiến trình PM2 của ViDub
	pm2 delete vidub

pm2-status: ## Trạng thái tiến trình PM2 của ViDub
	pm2 ls | grep -E 'vidub-|name' || true

pm2-logs: ## Log PM2 của ViDub (SERVICE=api|worker-cpu|worker-gpu|web để lọc)
	pm2 logs $(if $(SERVICE),vidub-$(SERVICE),vidub) --lines 200

up: ## Dựng stack Docker ở nền (STACK=...)
	$(ENV) $(COMPOSE) up -d
	$(COMPOSE) ps

down: ## Dừng stack Docker (giữ dữ liệu)
	$(ENV) $(COMPOSE) down

build: ## Dựng image (STACK=gpu dựng cả worker-gpu, khoảng 35 GB: chỉ trên máy demo)
	$(ENV) if [[ "$(STACK)" == "gpu" ]]; then
	  avail=$$(df -BG --output=avail "$$(docker info -f '{{.DockerRootDir}}')" | tail -1 | tr -dc 0-9)
	  if (( avail < 80 )); then echo "Ổ chứa Docker chỉ còn $${avail} GB, cần >= 80 GB để dựng worker-gpu." >&2; exit 1; fi
	fi
	$(COMPOSE) build

logs: ## Xem log (SERVICE=worker-gpu ...)
	$(ENV) $(COMPOSE) logs -f --tail=200 $(SERVICE)

ps: ## Trạng thái các container
	$(ENV) $(COMPOSE) ps

compose-check: ## Kiểm cú pháp mọi tổ hợp file compose
	$(ENV) cd $(ROOT)
	for extra in "" "-f docker-compose.gpu.yml" "-f docker-compose.dev.yml" "-f docker-compose.local.yml" \
	             "-f docker-compose.gpu.yml -f docker-compose.local.yml" "-f docker-compose.dev.yml -f docker-compose.local.yml"; do
	  docker compose -f docker-compose.yml $$extra --profile tools --profile web config -q
	  echo "OK docker-compose.yml $$extra"
	done

# ---------------------------------------------------------------------------------------------------- kiểm thử
test: test-dubcore test-server test-web ## Toàn bộ test (CPU, profile dev)

test-dubcore:
	$(ENV) cd $(ROOT)/dubcore && pytest -q

test-server: ## Test server (DB riêng: SERVER_TEST_DB=dub_test_x; tuần tự hoá bằng khoá file)
	$(ENV) cd $(ROOT)/server && DUB_TEST_DB_NAME=$(SERVER_TEST_DB) flock $(ROOT)/.cache/server-tests.lock pytest -q

test-web:
	$(ENV) cd $(ROOT)/web && npm run typecheck && npm run lint && npm run build

lint: ## ruff, eslint, tsc, shellcheck (qua uvx)
	$(ENV) cd $(ROOT)
	ruff check dubcore server && ruff check --config server/pyproject.toml scripts/seed_samples.py scripts/diagrams.py
	ruff format --check --config server/pyproject.toml scripts/seed_samples.py scripts/diagrams.py
	(cd web && npm run lint && npm run typecheck)
	uvx --from shellcheck-py shellcheck -x -P SCRIPTDIR scripts/*.sh docker/*.sh docker/postgres/*.sh

# ---------------------------------------------------------------------------------------------------- môi trường
envs: ## Dựng venv adapter bằng uv (ENVS="speech llm" để chọn; mặc định mọi env ML)
	$(ENV) $(ROOT)/scripts/build_envs.sh $(ENVS)

models: ## Tải hoặc liên kết model theo models.lock.yaml (STACK=local: --link; MODELS_ARGS="--check --all"...)
	$(ENV) cd $(ROOT) && uv run --script scripts/fetch_models.py $(MODELS_ARGS)

gen-api: ## Xuất OpenAPI rồi sinh lại web/src/api/schema.d.ts
	$(ENV) cd $(ROOT)/web && npm run gen:api

# ---------------------------------------------------------------------------------------------------- dữ liệu
seed: ## Dựng job mẫu, tài khoản demo và dữ liệu khu quản trị vào CSDL máy dev (SEED_ARGS="--reset"...)
	$(ENV) cd $(ROOT)/server && $(PY) $(ROOT)/scripts/seed_samples.py $(SEED_ARGS)

seed-docker: ## Như seed nhưng chạy trong container api của stack Docker
	$(ENV) $(COMPOSE) exec api python /app/scripts/seed_samples.py $(SEED_ARGS)

demo: ## Chuẩn bị máy demo: dựng stack, seed, kiểm /health
	$(MAKE) --no-print-directory up
	$(MAKE) --no-print-directory seed-docker
	$(ENV) port=$$(cd $(ROOT) && docker compose $(COMPOSE_FILES) port nginx 80 | sed 's/.*://')
	curl -fsS "http://127.0.0.1:$${port}/api/v1/health" && echo
	echo "Web: http://localhost:$${port}  (minhanh@example.com, quantri@example.com; mật khẩu in ở bước seed)"

backup: ## pg_dump + nén /data (bỏ phần tải lại được) ra backups/
	$(ENV) $(ROOT)/scripts/backup.sh

restore: ## Khôi phục từ backups/ (BACKUP_DATE=YYYYMMDD, mặc định bản mới nhất)
	$(ENV) $(ROOT)/scripts/restore.sh $(BACKUP_DATE)

# ---------------------------------------------------------------------------------------------------- công cụ
dub: ## Lồng tiếng một video bằng dòng lệnh: VIDEO=... PROFILE=dev|cpu_debug|gpu12 [TTS=...] [TRANSLATE=...] [LANG_SRC=zh]
	$(ENV) cd $(ROOT)
	[[ -n "$(VIDEO)" ]] || { echo "Thiếu VIDEO=<đường dẫn video>" >&2; exit 2; }
	cmd=($(PY) scripts/run_full.py "$(VIDEO)" --profile "$(PROFILE)" --lang "$(LANG_SRC)" \
	     $(if $(TTS),--tts "$(TTS)") $(if $(TRANSLATE),--translate "$(TRANSLATE)"))
	if [[ "$(PROFILE)" == gpu* ]]; then
	  free=$$(nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits | head -1 | tr -dc 0-9)
	  if (( free < $(GPU_MIN_FREE_MB) )); then
	    echo "GPU chỉ còn $${free} MiB trống (< $(GPU_MIN_FREE_MB)); dùng PROFILE=cpu_debug hoặc chờ GPU rảnh." >&2; exit 1
	  fi
	  flock $(GPU_LOCK) "$${cmd[@]}"
	else
	  "$${cmd[@]}"
	fi

bench: ## Benchmark TTS: SUITE=... PRESETS=a,b,c (run, score bằng venv bench, report)
	$(ENV) cd $(ROOT)
	flock $(GPU_LOCK) $(PY) -m dubcore.bench run --suite "$(SUITE)" --presets "$(PRESETS)"
	$(ROOT)/.venvs/bench/bin/python -m dubcore.bench score --suite "$(SUITE)"
	$(PY) -m dubcore.bench report --suite "$(SUITE)"

diagrams: ## Sơ đồ gọi hàm (code2flow) cho từng endpoint, orchestrator, runner ra docs/diagrams/
	$(ENV) cd $(ROOT)/server && $(PY) $(ROOT)/scripts/diagrams.py

trace-api: ## viztracer cho từng test endpoint ra $DUB_DATA_DIR/traces/api/ (DUB_TRACE=1)
	$(ENV) cd $(ROOT)/server && DUB_TRACE=1 DUB_TEST_DB_NAME=$(SERVER_TEST_DB) \
		flock $(ROOT)/.cache/server-tests.lock pytest -q -p no:cacheprovider tests -k contract

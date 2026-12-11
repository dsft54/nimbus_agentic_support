.DEFAULT_GOAL := up

COMPOSE := docker compose
ATTEMPT ?= 1
CONCURRENCY ?= 4

.PHONY: up up-llm migrate seed index-knowledge reindex-memory health health-llm test down clean eval load judge release-check check-document-update check-cancellation

up:
	$(COMPOSE) up -d --build --wait
	$(COMPOSE) run --rm support alembic upgrade head

up-llm:
	$(COMPOSE) --profile local-llm up -d --build --wait
	$(COMPOSE) run --rm support alembic upgrade head

health-llm:
	@curl --max-time 10 --fail --silent --show-error \
	  --output /dev/null --write-out 'LLM HTTP %{http_code}\n' \
	  http://127.0.0.1:8001/v1/models

migrate:
	$(COMPOSE) run --rm support alembic upgrade head

seed:
	$(COMPOSE) run --rm support python scripts/seed.py
	$(COMPOSE) run --rm support python scripts/index_knowledge.py

index-knowledge:
	$(COMPOSE) run --rm support python scripts/index_knowledge.py

reindex-memory:
	$(COMPOSE) run --rm support python scripts/reindex_memory.py

check-document-update:
	uv run python -m scripts.check_document_update

check-cancellation:
	uv run python -m scripts.check_cancellation

health:
	@$(COMPOSE) ps
	@printf 'Support liveness: '
	@curl --max-time 6 --fail --silent --show-error http://127.0.0.1:8000/health
	@printf '\nSupport dependencies: '
	@curl --max-time 6 --fail --silent --show-error http://127.0.0.1:8000/health/dependencies
	@printf '\nDomain liveness: '
	@curl --max-time 6 --fail --silent --show-error http://127.0.0.1:8002/health
	@printf '\nDomain dependencies: '
	@curl --max-time 6 --fail --silent --show-error http://127.0.0.1:8002/health/dependencies
	@printf '\nSupport LLM: '
	@curl --max-time 6 --silent --show-error \
	  --write-out ' HTTP %{http_code}\n' \
	  http://127.0.0.1:8000/health/llm || true
	@printf 'Jaeger UI: '
	@curl --retry 10 --retry-delay 1 --retry-all-errors --max-time 2 \
	  --fail --silent --show-error --output /dev/null \
	  --write-out 'HTTP %{http_code}' http://127.0.0.1:16686/
	@printf '\n'

test:
	uv run --locked pytest -q

down:
	$(COMPOSE) --profile local-llm down --remove-orphans

clean:
	$(COMPOSE) --profile local-llm down --volumes --remove-orphans

eval:
	$(MAKE) up-llm CONFIG=$(CONFIG)
	ALLOW_CASE_RESET=yes uv run python -m scripts.run_cases \
		--cases data/cases_eval.jsonl \
		--output artifacts/eval-$(CONFIG)-attempt$(ATTEMPT).jsonl

load:
	$(MAKE) up-llm CONFIG=$(CONFIG)
	uv run python -m scripts.load_test \
		--concurrency $(CONCURRENCY) \
		--count 30 \
		--warmup 3 \
		--output-prefix artifacts/load-$(CONFIG)-c$(CONCURRENCY)

judge:
	uv run python -m scripts.judge_facts \
		--config $(CONFIG) \
		--attempt $(ATTEMPT) \
		--output-prefix artifacts/judge-$(CONFIG)-attempt$(ATTEMPT)

release-check:
	$(MAKE) test
	ALLOW_CASE_RESET=yes uv run python -m scripts.run_cases \
		--cases data/cases_custom.jsonl \
		--output artifacts/release-check.jsonl
	$(MAKE) check-document-update
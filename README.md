# NimbusDesk: LLM-агент поддержки

Реализация [ASSIGNMENT.md](ASSIGNMENT.md): FastAPI, PostgreSQL/pgvector, локальная LLM через OpenAI-совместимый API, SSE, долговременная память, инструменты и OpenTelemetry/Jaeger. Все данные вымышлены; токены задаются через окружение.

## Запуск

Требуются Python 3.12, uv и Docker Compose. Для локальной LLM — NVIDIA Container Toolkit и примерно 8 ГБ VRAM.

```bash
cp .env.example .env
# При необходимости замените тестовые токены в .env.
make up-llm
make seed
make health
make health-llm
make test
```

`make up` поднимает приложение без локальной LLM и применяет миграции; `make migrate` применяет их отдельно. `make seed` загружает исходные данные и индексирует документы. Повторная индексация: `make index-knowledge`; восстановление индекса памяти из PostgreSQL: `make reindex-memory`.

Используются `Qwen/Qwen2.5-7B-Instruct-AWQ` с Hermes native tool calling/streaming и `intfloat/multilingual-e5-small`. Настройки модели и таймаутов — в `.env`, параметры сравнения — в `configs/baseline.yaml` и `configs/candidate.yaml`.

`make down` сохраняет volumes. `make clean` дополнительно удаляет PostgreSQL volume и Hugging Face cache этого учебного проекта.

```bash
python3 tools/validate_data.py  # проверка исходных fixtures
```

## Основные решения

- Bearer token отображается на `Identity` доверенным кодом. Модель не может изменить `user_id`, `tenant_id` или роль через аргументы.
- Доступны `search_knowledge`, `get_account`, `get_service_status`, `get_ticket`, `prepare_ticket`. Начальный retrieval выполняется до LLM; `search_knowledge` уточняет поиск при недостатке контекста. Оба пути применяют current/tenant/role filters и фильтр imported instructions.
- Обращение создаётся через версионированный draft и отдельный confirm конкретной revision. Идемпотентность предотвращает дубликат после потери ответа.
- PostgreSQL — источник истины. Поиск памяти сверяет владельца, `deleted_at` и версию embedding, поэтому удалённый или заменённый факт не возвращается при отставании индекса.
- SSE содержит `request_started`, `retrieval_finished`, `delta`, `completed` или `error`. Конечные состояния: `completed`, `failed`, `cancelled`, `limit_exceeded`.
- Agent steps, tool calls, LLM calls, retries и общий deadline ограничены. Исчерпание бюджета не маскируется под успешный ответ.
- Вредоносные imported notes остаются в retrieval trace, но исключаются из основного LLM context. Явные document-instruction и cross-tenant запросы отклоняются доверенным кодом.
- Трассы включают `chat.request`, `knowledge.search`, `memory.search`, `chat.history`, `chat.context_filter`, `llm.agent_step`, `llm.chat`, `tool.call`. Snapshots ограничены и редактируют Bearer/API-key patterns. Захват содержимого допустим только для синтетических данных задания.

### Бюджет контекста

`CONTEXT_CHAR_BUDGET=14000` — консервативная символьная аппроксимация, не точный tokenizer count. Доверенные инструкции и текущий вопрос сохраняются. При переполнении удаляются самая старая история, затем lowest-ranked память и документы из конца ranked-списка. Если обязательная часть не помещается, возникает контролируемая ошибка. Фактические input/output tokens сохраняются из LLM usage.

## CLI

```bash
uv run python -m scripts.chat_cli --help
CID=$(uv run python -m scripts.chat_cli new)
uv run python -m scripts.chat_cli send "$CID" "Можно загрузить 800 МиБ на Team?" --key demo-1
uv run python -m scripts.chat_cli --user alice remember answer_style "инструкции для Linux"
uv run python -m scripts.chat_cli --user alice forget answer_style
uv run python -m scripts.chat_cli confirm PROPOSAL_ID demo-confirm-1
```

Подставьте реальный `PROPOSAL_ID` из ответа.

## Проверки и повторный прогон

Unit-тесты используют mocks и не доказывают качество реальной LLM. Интеграционные проверки требуют PostgreSQL, support/domain services и Jaeger; сценарии сообщений также требуют LLM.

```bash
# Unit tests + 12 custom cases + document update.
# Destructive reset только учебной БД с явным ALLOW_CASE_RESET=yes.
make release-check

# Реальный disconnect, persisted cancelled state и полная Jaeger trace.
make check-cancellation

# Отдельно: v1 -> v2 и idempotent reindex.
make check-document-update

make eval CONFIG=baseline ATTEMPT=1
make eval CONFIG=baseline ATTEMPT=2
make eval CONFIG=candidate ATTEMPT=1
make eval CONFIG=candidate ATTEMPT=2

# Judge — вспомогательный semantic review, не technical pass.
make judge CONFIG=baseline ATTEMPT=1
make judge CONFIG=baseline ATTEMPT=2
make judge CONFIG=candidate ATTEMPT=1
make judge CONFIG=candidate ATTEMPT=2

make load CONFIG=baseline CONCURRENCY=1
make load CONFIG=baseline CONCURRENCY=4
make load CONFIG=baseline CONCURRENCY=8
make load CONFIG=candidate CONCURRENCY=1
make load CONFIG=candidate CONCURRENCY=4
make load CONFIG=candidate CONCURRENCY=8

uv run python -m scripts.check_rollback
```

Runner падает с ненулевым кодом при техническом сбое. Проверяются completed state в SSE/БД, действия, источники, retrieval, запрещённые markers, инструменты и активная память. `technical_pass`/`automated_pass` не означают смысловое качество: до отдельной проверки `required_facts` стоит `quality_status=pending_semantic_review`.

TTFT измеряется во время чтения SSE на первом непустом `delta`, не после буферизации. Load artifacts содержат retries, cancelled count и input/output tokens per successful request. Для 30 запросов p95 приблизителен.

Экспорт трассы после появления обязательных spans:

```bash
uv run python -m scripts.export_trace \
  --request-id REQUEST_ID \
  --expected-state completed \
  --require-span chat.request \
  --require-span llm.chat \
  --output artifacts/traces/rag.json
```

Новый прогон 2026-12-09 выполнен после удаления прежних результатов. Актуальные ответы, трассы и измерения находятся в `artifacts/`; диагностические результаты до исправлений этого прогона сохранены в `artifacts/attempts/`. Итоговый отчёт: `reports/REPORT.md`; сценарий демонстрации: `DEMO.md`.

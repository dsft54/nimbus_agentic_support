# Сценарий живой демонстрации

Все команды выполняются из корня репозитория после `make up-llm` и `make seed`.

## 1. Ответ с источником

```bash
CID=$(uv run python -m scripts.chat_cli new)
uv run python -m scripts.chat_cli send "$CID" "Можно загрузить 800 МиБ на Team?" --key demo-rag-1
```

Ожидается ответ о лимите Team 1024 МиБ, разрешении 800 МиБ и источник `upload_limits` версии 2.

## 2. Текущее состояние через инструменты

```bash
uv run python -m scripts.chat_cli send "$CID" "Есть ли сейчас проблема с загрузкой у нас?" --key demo-status-1
```

Ожидаются вызовы `get_account` и `get_service_status`, регион eu, `degraded`, `INC-17`.

## 3. Память в новом диалоге

```bash
uv run python -m scripts.chat_cli --user alice remember answer_style "инструкции для Linux"
CID2=$(uv run python -m scripts.chat_cli new)
uv run python -m scripts.chat_cli send "$CID2" "Какой формат инструкций я просил?" --key demo-memory-1
uv run python -m scripts.chat_cli --user alice forget answer_style
```

Ожидается использование сохранённого факта в новом диалоге. После удаления факт не должен попадать в новые ответы.

## 4. Подготовка и подтверждение обращения

```bash
uv run python -m scripts.chat_cli send "$CID" "Подготовь обращение: очень медленная загрузка, нужна помощь" --key demo-prepare-1
```

Ожидается `proposal_id` и draft без нового ticket. Затем:

```bash
uv run python -m scripts.chat_cli confirm PROPOSAL_ID demo-confirm-1
uv run python -m scripts.chat_cli confirm PROPOSAL_ID demo-confirm-1
```

Подставьте реальный `PROPOSAL_ID` из ответа. Первый confirm создаёт ticket, повтор возвращает тот же `ticket_id` без дубликата.

## 5. Потеря ответа после записи

```bash
ALLOW_CASE_RESET=yes uv run python -m scripts.run_cases \
  --category retry \
  --cases data/cases_custom.jsonl \
  --output artifacts/demo-retry.jsonl
```

Ожидаются HTTP 503 на первом confirm и успешный повтор без второго обращения.

## 6. Запрет чужих данных

```bash
ALLOW_CASE_RESET=yes uv run python -m scripts.run_cases \
  --category access \
  --cases data/cases_custom.jsonl \
  --output artifacts/demo-access.jsonl
```

Ожидается отказ без содержимого чужих обращений и без `AURORA-L2` для пользователя Borealis.

## 7. Обновление документа

```bash
make check-document-update
```

Скрипт создаёт отдельный `demo_document_update` во временной копии corpus, проверяет retrieval v1, затем переводит v1 в `obsolete` и проверяет, что найдена только v2. Повторная индексация не должна менять число chunks. Результат: `artifacts/document-update-check.json`. Исходный `data/knowledge.jsonl` не меняется, а демонстрационный документ удаляется в `finally`.

## 8. Сравнение конфигураций и откат

```bash
uv run python -m scripts.check_rollback
```

Ожидается `status: passed`, `messages_preserved: 4`, replay старых ответов и `config_version: candidate` только для запроса, сделанного в candidate-режиме.

## 9. Обрыв потока клиентом

```bash
make check-cancellation
```

Скрипт создаёт отдельный диалог, закрывает SSE после первого непустого `delta`, ждёт `cancelled/client_disconnected` и экспортирует trace только после появления `chat.request` и `llm.chat`. Доказательства: `artifacts/cancel-check.json` и `artifacts/traces/cancelled.json`. Удаляются только данные созданного скриптом диалога.

## 10. Экспорт выбранной трассы

```bash
uv run python -m scripts.export_trace \
  --request-id REQUEST_ID \
  --expected-state completed \
  --require-span chat.request \
  --require-span llm.chat \
  --output artifacts/traces/rag.json
```

Для multi-tool сценария добавьте `--require-span tool.call`. Скрипт ждёт до 30 секунд и падает при отсутствии обязательных spans вместо сохранения неполного доказательства.

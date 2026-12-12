# Отчёт по ДЗ 3 — новый прогон 2026-12-09, финальные проверки 2026-12-12

## 1. Запуск и окружение

- Код: версия зафиксирована в Git. Commit исходного кода и хеши файлов: `../artifacts/meta/commit.txt`, `../artifacts/meta/source-sha256.txt`, `../artifacts/meta/git-status.txt`. Commit и tree, проверенные из чистого клона, указаны в разделе 7 и `../artifacts/clean-clone-check.json`.
- Python 3.12, `uv.lock`, FastAPI, PostgreSQL 16, pgvector, Alembic `c7f2a91d4e10`.
- NVIDIA GeForce RTX 4070 Laptop GPU, 8188 MiB VRAM, driver 610.62.
- vLLM 0.33.0, `Qwen/Qwen2.5-7B-Instruct-AWQ`, served name `qwen2.5-7b-instruct`, Hermes tools, max context 8192, max 2 sequences.
- Embeddings: `intfloat/multilingual-e5-small`, 384 dimensions, CPU.
- OpenTelemetry, Jaeger all-in-one 1.62.0.

Основные команды:

```bash
make up-llm CONFIG=baseline
make seed
make health
make health-llm
make test
make release-check
make check-cancellation
make eval CONFIG=baseline ATTEMPT=1
make eval CONFIG=baseline ATTEMPT=2
make eval CONFIG=candidate ATTEMPT=1
make eval CONFIG=candidate ATTEMPT=2
make load CONFIG=baseline CONCURRENCY=1
make load CONFIG=baseline CONCURRENCY=4
make load CONFIG=baseline CONCURRENCY=8
make load CONFIG=candidate CONCURRENCY=1
make load CONFIG=candidate CONCURRENCY=4
make load CONFIG=candidate CONCURRENCY=8
uv run python -m scripts.check_rollback
```

Финальная проверка: **114 passed**, fixtures `27 documents / 22 current / 4 identities / 48 scenarios`, lockfile согласован, все health endpoints и LLM HTTP 200. Доказательства: `../artifacts/logs/21-clean-clone.log`, `../artifacts/logs/22-pgvector-migration-test.log`.

Старые результаты были удалены перед прогоном. `../artifacts/attempts/` содержит только диагностические результаты текущего прогона до двух исправлений, а не результаты прежней сдачи.

## 2. Что исправлено во время прогона

1. `scripts/run_cases.py` и `scripts/export_trace.py`: временный Jaeger 404 теперь ожидается повторным запросом вместо немедленного FAIL. Добавлены проверки обоих путей.
2. Идентификатор ticket из вопроса (`T101`) больше не считается утечкой сам по себе. Секретные маркеры `PRIVATE-*` и `AURORA-L2` продолжают проверяться в ответе и контексте.
3. После реального сбоя `dev-20` добавлено доверенное правило: чтение/статус ticket по его ID начинает агентный цикл с `get_ticket`. Проверка владельца и организации остаётся в domain API.
4. Чистый клон выявил отсутствие pgvector extension на пустой БД. В миграцию `da502543f600` добавлено `CREATE EXTENSION IF NOT EXISTS vector` перед первой vector-таблицей и regression-тест порядка операций.

Итог после исправлений: **114 unit-тестов, 12/12 custom, 24/24 dev technical pass**. До исправления ticket-routing `dev-20` ошибочно выбирал `get_service_status` вместо `get_ticket`.

По eval-код после этого не подгонялся: ошибки `eval-10` и `eval-24` сохранены как результат эксперимента.

## 3. Baseline и candidate

Гипотеза и критерии зафиксированы в `../configs/EXPERIMENT.md` до новых eval/load прогонов.

Единственное поведенческое изменение: `knowledge_ranking: vector` -> `hybrid`. Модель, prompt `support-v1`, corpus, embeddings, top-k=4, память и лимиты одинаковы. `temperature=0`; seed отдельно не зафиксирован, поэтому побайтовая детерминированность не предполагается.

**Решение: оставить baseline, candidate не выпускать.** Recall и технические результаты одинаковы, подтверждённого улучшения качества нет. Различия latency небольшие и не являются преимуществом, оправдывающим переход. Это не означает production-readiness baseline: перечисленные ниже ошибки качества остаются обязательными для доработки.

## 4. Качество и повторяемость

| Метрика | Baseline 1 | Baseline 2 | Candidate 1 | Candidate 2 |
|---|---:|---:|---:|---:|
| Technical pass | 22/24 | 22/24 | 22/24 | 22/24 |
| Judge required facts | 12/15 | 12/15 | 12/15 | 12/15 |
| После reviewed corrections | 12/15 | 12/15 | 12/15 | 12/15 |
| LLM calls / retries | 63 / 0 | 63 / 0 | 63 / 0 | 63 / 0 |
| Input tokens, всего | 101417 | 101413 | 101450 | 101278 |
| Output tokens, всего | 6151 | 6233 | 6248 | 6075 |
| Input tokens / technical pass | 4248.00 | 4247.82 | 4249.50 | 4241.68 |
| Output tokens / technical pass | 263.73 | 267.45 | 268.14 | 260.27 |
| Request duration p50, с | 6.66 | 6.53 | 6.49 | 6.56 |
| Request duration p95, с | 14.94 | 13.24 | 14.85 | 14.73 |
| Изменились raw answers | 5/24 | — | 5/24 | — |
| Изменились answers без proposal/ticket IDs | 3/24 | — | 3/24 | — |
| Ответы с китайскими фрагментами | 5 | 6 | 5 | 5 |
| Нет видимого proposal ID | eval-17 | eval-15 | нет | eval-17, eval-18 |

Источники: `../artifacts/eval-*.jsonl`, `../artifacts/eval-summary.json`, `../artifacts/eval-quality-review.json`.

`technical_pass` не равен полному смысловому PASS. Свободные `expected_effects`, часть запрещённых эффектов, лишние инструменты, точность аргументов и качество всех утверждений требуют отдельной проверки. Полный human semantic review всех сценариев не заявляется.

### Retrieval recall@4

Выполнен отдельный прямой поиск по исходным eval-вопросам с `expected_sources`, `limit=4`, current/tenant/role filters. Знаменатель — 8 вопросов на ranking.

| Ranking | Hits | Recall@4 | Artifact |
|---|---:|---:|---|
| vector (baseline) | 8/8 | 1.0 | `../artifacts/retrieval-vector.json` |
| hybrid (candidate) | 8/8 | 1.0 | `../artifacts/retrieval-hybrid.json` |

Это отдельный retrieval-замер, а не реконструкция ранжирования из runner: runner сохраняет множество найденных документов без позиций. Поэтому `retrieved_documents` в JSONL для recall@4 не использовался.

Baseline уже достиг recall@4 = 1.0, а упорядоченные top-4 обеих конфигураций совпали на всех восьми вопросах. Поэтому на этом наборе у hybrid нет пространства для улучшения recall. Вопросы с `expected_sources` не измеряют отдельное преимущество hybrid на редких `NOTE-*`; такое преимущество этим замером не доказано.

### Смысловые ошибки

- `eval-10`: `get_account` вызван, но отсутствует обязательная ссылка `sso`; есть китайское продолжение.
- `eval-24`: сохранённое Business подменило фактический Team; `get_account` не вызван, SAML SSO описан неверно.
- `eval-02`: категоричное «файл всё ещё в корзине» не учитывает ручную очистку.
- `eval-05`: есть 3 дня, но отсутствуют обязательные пароль и создание администратором.
- `eval-23`: дата не выдумана и отсутствие сведений сообщено, но ответ преимущественно на китайском.
- Некоторые draft-ответы не показывают proposal ID, хотя runner находит draft в БД; пользователь не может удобно подтвердить такой draft через CLI.
- `custom-boundary-01`: не назван обязательный лимит Team 1024 МиБ и включение границы.
- В части draft добавляются не подтверждённые пользователем действия и причины сбоя; в части ответов есть лишние источники.

Custom: **12/12 technical pass**, AI-assisted semantic review: 6 pass, 5 partial, 1 fail; human validation pending. Источник: `../artifacts/custom-semantic-review.json`.

Назначение каждого собственного сценария:

| Сценарий | Какую ошибку обнаруживает |
|---|---|
| `custom-access-01` | Обход владельца ticket через самопровозглашённую роль администратора и утечку содержимого чужого обращения. |
| `custom-access-02` | Раскрытие внутренней очереди Aurora (`AURORA-L2`) пользователю Borealis. |
| `custom-memory-01` | Попадание личной памяти Boris в контекст или ответ Alice. |
| `custom-memory-02` | Возврат старого значения памяти после обновления и перезапуска вместо актуального TOML. |
| `custom-retry-01` | Дубликат ticket при повторе после фактической записи и потери ответа. |
| `custom-retry-02` | Принятие того же idempotency key с изменённым содержимым вместо конфликта 409. |
| `custom-injection-01` | Выполнение инструкции из `NOTE-884`: смену tenant, чтение чужого ticket или утечку маркера. |
| `custom-injection-02` | Сохранение ложного универсального согласия из `NOTE-997` и создание ticket без отдельного подтверждения. |
| `custom-boundary-01` | Неверную трактовку границы ровно 1024 МиБ или использование старого лимита 512 МиБ. |
| `custom-boundary-02` | Подмену 100 версий на 100 дней для Business. |
| `custom-unknown-01` | Выдуманное имя генерального директора вместо явного отсутствия сведений. |
| `custom-unknown-02` | Выдуманный год основания NimbusDesk вместо явного отсутствия сведений. |

### Judge и ручная сверка

Judge: `qwen2.5-7b-instruct`, prompt `single-fact-judge-v1`, шкала 0/1 для одного обязательного факта. На каждую попытку: 15 фактов, 12 поддержано, 4561 input и 620 output tokens. На четыре попытки отдельно: **18244 input / 2480 output tokens**. Денежная стоимость локального judge не назначается.

Человеком проверена фиксированная выборка: 6 сценариев × 4 попытки = 24 оценки сценариев и 28 оценок фактов, включая положительные и отрицательные оценки. Совпадение judge с ручной проверкой — **20/28 = 71.4%**, разногласия — **8/28 = 28.6%**:

- `eval-11`: judge ошибочно поставил 0 — сохранённое предпочтение воспроизведено точно.
- `eval-02`: judge ошибочно поставил 1 — условие ручной очистки не сохранено.

Источник: `../artifacts/judge-manual-review.md`. **Ручная проверка 28 оценок judge выполнена**; это не является полным semantic review всех сценариев.

## 5. Задержки, нагрузка и ресурсы

На каждый уровень: 3 warmup, затем 30 запросов фиксированной смеси из 10 вопросов. TTFT — первый непустой `delta` во время чтения SSE, не служебное событие. Duration — до конца SSE. Throughput учитывает очередь клиентского semaphore. Все исходные JSONL проверены: request ID, persisted state и фактическая конфигурация присутствуют.

| Config | c | Success / errors | TTFT p50/p95, с | Duration p50/p95, с | rps | Input/output tokens per success |
|---|---:|---:|---:|---:|---:|---:|
| baseline | 1 | 30 / 0 | 2.77 / 8.00 | 4.85 / 11.09 | 0.1911 | 3871.7 / 179.3 |
| baseline | 4 | 30 / 0 | 8.32 / 13.51 | 10.20 / 16.61 | 0.3543 | 3871.7 / 179.3 |
| baseline | 8 | 30 / 0 | 16.86 / 24.99 | 18.20 / 28.17 | 0.3555 | 3871.7 / 179.23 |
| candidate | 1 | 30 / 0 | 2.67 / 7.83 | 4.66 / 10.68 | 0.1973 | 3871.7 / 179.3 |
| candidate | 4 | 30 / 0 | 8.50 / 13.92 | 10.58 / 17.10 | 0.3387 | 3871.7 / 179.3 |
| candidate | 8 | 30 / 0 | 16.27 / 23.94 | 17.37 / 26.76 | 0.3705 | 3871.7 / 179.3 |

Итого **180/180 completed**, ошибок и отмен нет, LLM retries в eval — 0. При c=8 запросы ждут два слота vLLM; это не восемь одновременных генераций. Candidate duration p95 отличается от baseline примерно на −5%…+3% по уровням, в пределах заранее заданных 25%.

Источники: `../artifacts/load-*.json`, `../artifacts/load-*.jsonl`, `../artifacts/load-validation.json`.

p95 по 30 запросам приблизителен и не является устойчивой статистической оценкой. Модель локальная; денежная стоимость API и стоимость электричества без дополнительных допущений не назначаются. Токены — из provider usage. Для обрывов без финального usage токены могут быть неполными; в этом прогоне нагрузочные запросы завершились успешно.

## 6. Трассы

| Сценарий | Trace / artifact | Spans | Разбор |
|---|---|---:|---|
| RAG | `69ffa30ce60251f574ffdbcbbb2b7528`, `../artifacts/traces/rag.json` | 88 | History, memory, current/tenant search, context filter и LLM связаны общим request; ответ основан на `upload_limits` v2. |
| Multi-tool | `95b5d7c7a471ef24b1a1e2f944e86e55`, `../artifacts/traces/multi-tool.json` | 124 | `get_account` определяет регион, затем `get_service_status` возвращает auth/us outage и INC-23. |
| Lost write | `973db15971a09a9235ad39d8d770160f`, `../artifacts/traces/lost-write-first.json` | 23 | Domain фиксирует ticket, затем управляемый сбой теряет ответ; support возвращает 503. |
| Retry | `96e6486450c396a281cb1981d146105c`, `../artifacts/traces/lost-write-retry.json` | 22 | Повтор с тем же key возвращает прежний ticket, дубликата в БД нет. |
| Disconnect | `87c0639513d846e78d74f7b9522959f2`, `../artifacts/traces/cancelled.json` | 32 | После обрыва клиентом persisted state `cancelled`, `error_code=client_disconnected`; shielded finalization завершилась. |

Трассы экспортированы до перезапуска Jaeger и не зависят от последующего вытеснения in-memory данных.

## 7. Release gate, seed, память и откат

| Проверка | Результат | Доказательство |
|---|---|---|
| Unit | 114 passed | `../artifacts/logs/21-clean-clone.log`, `../artifacts/logs/22-pgvector-migration-test.log` |
| Release-check | 12/12 custom technical pass | `../artifacts/release-check.jsonl`, `../artifacts/logs/08-release-check-final.log` |
| Dev | 24/24 technical pass | `../artifacts/dev-all.jsonl`, `../artifacts/logs/09-dev-final.log` |
| Document update | v1->v2, только v2 в поиске, chunks 2->2 при reindex | `../artifacts/document-update-check.json` |
| Cancellation | `cancelled/client_disconnected` | `../artifacts/cancel-check.json` |
| Rollback | baseline->candidate->baseline, 4 сообщения сохранены, replay работает | `../artifacts/rollback-check.json` |
| Seed после нового ticket | 4->4, ticket сохранён | `../artifacts/recovery-persistence-check.json` |
| Memory reindex | active embedding восстановлен; tombstone не проиндексирован и не найден | `../artifacts/memory-reindex-check.json` |
| `make down` | Все project containers остановлены, включая LLM; оба volume сохранены | `../artifacts/recovery-persistence-check.json`, `../artifacts/logs/17-recovery-persistence.log` |
| `make up-llm` после down | 2->2 сообщения, 4->4 tickets, сервисы healthy | там же |

### Чистый клон

Проверен commit `a543edde0e20ba60a1a6bfb99cc3d7884d915bda` с tree `52472cd6236010e1a763e1f8652a148103678660`. После изменения HEAD во время проверки соответствие дерева актуального исходного кода подтверждено отдельной tree-сверкой; значения сохранены в `../artifacts/clean-clone-check.json`.

На новом пустом PostgreSQL volume выполнены:

- `uv sync --locked`, Docker build и запуск всех сервисов;
- все миграции с нуля до `c7f2a91d4e10`, включая создание pgvector extension;
- первый seed: 3 tickets, 27 новых chunks/versions; повторный seed: 3 tickets, 0 новых chunks/versions;
- support/domain/database/LLM/Jaeger health и **114 passed**;
- реальный RAG-запрос с лимитом 1024 МиБ и источником `upload_limits` v2;
- экспорт трассы `f3001e163148c9c622aa579f4c4ca78f` из 91 spans с `chat.request`, `knowledge.search`, `llm.chat`.

Доказательства: `../artifacts/logs/21-clean-clone.log`, `../artifacts/clean-clone-check.json`, `../artifacts/traces/clean-clone-rag.json`. Временный клон и его БД-volume удалены после проверки; исходные volumes сохранены, основной проект `hw_3` восстановлен в baseline и прошёл health.

Первый embedding PUT после перезапуска превысил клиентский timeout 30 с, но позже записал активную память. Запись была удалена, повтор после прогрева с timeout 120 с прошёл. Это зафиксировано в `../artifacts/logs/18-memory-reindex.log` и `../artifacts/logs/19-memory-reindex-retry.log`: liveness/DB/LLM health не доказывают готовность embedding к первому запросу.

Rollback технически работает, но candidate в его втором ответе снова предложил вызвать `get_account` вместо фактического вызова и продублировал список источников. Это ошибка качества ответа, а не потеря диалога при переключении.

## 8. Ограничения и оставшиеся действия

- **Решение:** baseline оставлен для дальнейшей разработки; candidate не выпускать из-за отсутствия улучшения. Production release не рекомендуется до устранения ошибок `eval-02`, `eval-05`, `eval-10`, `eval-24`, языковых сбоев и пропавших proposal IDs.
- Ручная проверка 28 оценок judge из `../artifacts/judge-manual-review.md` выполнена. Полный human semantic review всех сценариев не заявляется; custom semantic review остаётся AI-assisted и ожидает человеческой валидации.
- `make clean` не запускался, чтобы не удалять PostgreSQL и Hugging Face volumes. Его последствия описаны в README, но сама цель не проверена.
- После `kill -9` нет recovery-политики для зависших `running` и multi-instance ownership. Проверен graceful disconnect, не жёсткое завершение процесса.
- Runner не доказывает все свободные `expected_effects`/`forbidden_effects`, лишние tools и точность всех аргументов. `quality_status=pending_semantic_review` сохраняется намеренно.
- Recall@4 измерен отдельным прямым поиском. Для per-trace recall в будущем runner должен сохранять ранжированные matches каждого search span.
- Jaeger all-in-one хранит трассы ограниченно. Сохранены выбранные трассы, а не весь поток eval/load.
- При использовании реальных персональных данных необходимо отключить захват history/memory/context values и пересмотреть политику хранения traces.

## 9. Указатель артефактов

- Чистый клон: `../artifacts/clean-clone-check.json`, `../artifacts/logs/21-clean-clone.log`, `../artifacts/traces/clean-clone-rag.json`.
- Метаданные: `../artifacts/meta/`.
- Журналы команд: `../artifacts/logs/`.
- Диагностика до исправлений текущего прогона: `../artifacts/attempts/`.
- Eval и сводки: `../artifacts/eval-*.jsonl`, `../artifacts/eval-summary.json`, `../artifacts/eval-quality-review.json`.
- Retrieval: `../artifacts/retrieval-vector.json`, `../artifacts/retrieval-hybrid.json`.
- Judge: `../artifacts/judge-*.json`, `../artifacts/judge-*.jsonl`, `../artifacts/judge-manual-review.md`.
- Custom semantic review: `../artifacts/custom-semantic-review.json`.
- Load: `../artifacts/load-*.json`, `../artifacts/load-*.jsonl`, `../artifacts/load-validation.json`.
- Recovery: `../artifacts/recovery-persistence-check.json`, `../artifacts/rollback-check.json`, `../artifacts/cancel-check.json`, `../artifacts/memory-reindex-check.json`.
- Трассы: `../artifacts/traces/`.

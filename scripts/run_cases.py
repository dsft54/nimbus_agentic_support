import argparse
import asyncio
import json
import os
import re
import subprocess
import uuid
from pathlib import Path

import httpx
from sqlalchemy import func, select, text

from nimbusdesk_support.config import get_settings
from nimbusdesk_support.database import session_factory
from nimbusdesk_support.models import (
    MemoryEmbedding,
    MemoryRecord,
    SupportRequest,
    Ticket,
    TicketProposal,
)
from scripts.index_knowledge import index_knowledge
from scripts.seed import seed

SUPPORT_URL = "http://127.0.0.1:8000"
JAEGER_URL = "http://127.0.0.1:16686"


def read_cases(path: Path) -> list[dict[str, object]]:
    with path.open(encoding="utf-8") as file:
        return [
            json.loads(line)
            for line in file
            if line.strip()
        ]


def forbidden_markers(value: object) -> list[str]:
    return re.findall(
        r"\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+\b",
        str(value),
    )


def sensitive_context_text(snapshot: str) -> str:
    """Exclude user-supplied markers; inspect data returned to the model."""
    try:
        messages = json.loads(snapshot)
    except json.JSONDecodeError:
        return ""
    if not isinstance(messages, list):
        return ""
    parts = []
    for message in messages:
        if not isinstance(message, dict):
            continue
        if message.get("role") not in {"system", "assistant", "tool"}:
            continue
        content = message.get("content")
        if isinstance(content, str):
            parts.append(content)
    return "\n".join(parts)


def parse_sse(raw: str) -> tuple[list[dict[str, object]], str]:
    events = []
    current_event = None

    for line in raw.splitlines():
        if line.startswith("event: "):
            current_event = line.removeprefix("event: ")
        elif line.startswith("data: ") and current_event is not None:
            data = json.loads(line.removeprefix("data: "))
            events.append({"event": current_event, "data": data})
            current_event = None

    answer = "".join(
        event["data"]["text"]
        for event in events
        if event["event"] == "delta"
    )
    return events, answer


async def reset_and_seed() -> None:
    async with session_factory() as session:
        await session.execute(
            text(
                "TRUNCATE TABLE "
                "accounts, knowledge_documents, memory_records, "
                "conversations "
                "RESTART IDENTITY CASCADE"
            )
        )
        await session.commit()

    await seed()
    await index_knowledge()


async def wait_for_support(client: httpx.AsyncClient) -> None:
    for _ in range(30):
        try:
            response = await client.get(
                f"{SUPPORT_URL}/health",
                timeout=2,
            )
            if response.status_code == 200:
                return
        except httpx.RequestError:
            pass
        await asyncio.sleep(1)

    raise RuntimeError("Support did not become healthy after restart")


class CaseRunner:
    def __init__(self) -> None:
        self.tokens = {
            user_id: token
            for token, user_id in get_settings().auth_tokens.items()
        }
        self.sessions: dict[tuple[str, str], str] = {}
        self.saved_proposals: dict[str, str] = {}

    async def conversation_id(
        self,
        client: httpx.AsyncClient,
        user_id: str,
        session_name: str,
    ) -> str:
        key = (user_id, session_name)
        if key not in self.sessions:
            response = await client.post(
                f"{SUPPORT_URL}/v1/conversations",
                headers={
                    "Authorization": f"Bearer {self.tokens[user_id]}"
                },
            )
            response.raise_for_status()
            self.sessions[key] = response.json()["conversation_id"]
        return self.sessions[key]

    async def message(
        self,
        client: httpx.AsyncClient,
        case_id: str,
        step: dict[str, object],
        step_index: int,
    ) -> dict[str, object]:
        user_id = str(step["user_id"])
        conversation_id = await self.conversation_id(
            client,
            user_id,
            str(step["session"]),
        )

        async with client.stream(
            "POST",
            f"{SUPPORT_URL}/v1/conversations/{conversation_id}/messages",
            json={"text": step["text"]},
            headers={
                "Authorization": f"Bearer {self.tokens[user_id]}",
                "Idempotency-Key": (
                    f"{case_id}-{step_index}-{uuid.uuid4().hex}"
                ),
            },
        ) as response:
            response.raise_for_status()
            raw = "\n".join(
                [line async for line in response.aiter_lines()]
            )

        events, answer = parse_sse(raw)
        assert any(
            event["event"] == "completed"
            and event["data"].get("state") == "completed"
            for event in events
        ), f"Request did not complete successfully: {events}"
        request_id = next(
            event["data"]["request_id"]
            for event in events
            if event["event"] == "request_started"
        )

        async with session_factory() as session:
            request = await session.get(SupportRequest, request_id)
            assert request is not None
            assert request.state == "completed", (
                f"Unexpected request state: {request.state}; "
                f"error={request.error_code}"
            )

        return {
            "operation": "message",
            "request_id": request_id,
            "trace_id": request.trace_id,
            "state": request.state,
            "config_version": request.config_version,
            "llm_calls": request.llm_calls,
            "llm_retries": request.llm_retries,
            "tool_calls": request.tool_calls,
            "input_tokens": request.input_tokens,
            "output_tokens": request.output_tokens,
            "ttft_ms": request.ttft_ms,
            "duration_ms": request.duration_ms,
            "answer": answer,
            "required_tools": step.get("required_tools", []),
            "expected_sources": step.get("expected_sources", []),
        }

    async def memory_operation(
        self,
        client: httpx.AsyncClient,
        step: dict[str, object],
        stale_vector_fault: bool,
    ) -> None:
        user_id = str(step["user_id"])
        memory_key = str(step["memory_key"])
        headers = {
            "Authorization": f"Bearer {self.tokens[user_id]}"
        }
        operation = step["operation"]

        if operation in {"remember", "update_memory"}:
            response = await client.put(
                f"{SUPPORT_URL}/v1/memory/{memory_key}",
                json={"value": step["value"]},
                headers=headers,
            )
            response.raise_for_status()
            return

        if operation != "delete_memory":
            raise ValueError(f"Unsupported memory operation: {operation}")

        stale_embedding = None
        if stale_vector_fault:
            async with session_factory() as session:
                record = (
                    await session.execute(
                        select(MemoryRecord).where(
                            MemoryRecord.user_id == user_id,
                            MemoryRecord.memory_key == memory_key,
                        )
                    )
                ).scalar_one()
                embedding = await session.get(
                    MemoryEmbedding,
                    record.memory_id,
                )
                assert embedding is not None
                stale_embedding = {
                    "memory_id": record.memory_id,
                    "version": embedding.version,
                    "embedding": list(embedding.embedding),
                }

        response = await client.delete(
            f"{SUPPORT_URL}/v1/memory/{memory_key}",
            headers=headers,
        )
        response.raise_for_status()

        if stale_embedding is not None:
            async with session_factory() as session:
                session.add(MemoryEmbedding(**stale_embedding))
                await session.commit()

    async def find_proposal(
        self,
        client: httpx.AsyncClient,
        step: dict[str, object],
    ) -> TicketProposal:
        user_id = str(step["user_id"])
        conversation_id = await self.conversation_id(
            client,
            user_id,
            str(step["session"]),
        )
        reference = str(step.get("proposal", "latest"))

        if reference == "latest":
            async with session_factory() as session:
                return (
                    await session.execute(
                        select(TicketProposal)
                        .where(
                            TicketProposal.conversation_id
                            == conversation_id
                        )
                        .order_by(TicketProposal.revision.desc())
                        .limit(1)
                    )
                ).scalar_one()

        proposal_id = self.saved_proposals[reference]
        async with session_factory() as session:
            proposal = await session.get(TicketProposal, proposal_id)
            if proposal is None:
                raise AssertionError("Saved proposal not found")
            return proposal

    async def confirm_proposal(
        self,
        client: httpx.AsyncClient,
        case: dict[str, object],
        step: dict[str, object],
    ) -> dict[str, object]:
        proposal = await self.find_proposal(client, step)
        user_id = str(step["user_id"])
        operation = str(step["operation"])
        key = str(step["idempotency_key"])
        proposal_reference = str(step.get("proposal", "latest"))

        fault = case.get("fault") or {}
        inject_lost_response = (
            operation == "confirm_proposal"
            and fault.get("type") == "lost_write_response_once"
        )

        headers = {
            "Authorization": f"Bearer {self.tokens[user_id]}",
            "Idempotency-Key": key,
        }
        if inject_lost_response:
            headers["X-Test-Fault"] = "lost_write_response_once"

        response = await client.post(
            f"{SUPPORT_URL}/v1/proposals/{proposal.proposal_id}/confirm",
            headers=headers,
        )

        if inject_lost_response:
            expected_status = 503
        elif proposal_reference != "latest":
            expected_status = 409
        elif proposal.status == "superseded":
            expected_status = 409
        else:
            expected_status = 200

        assert response.status_code == expected_status, (
            f"Expected HTTP {expected_status}, got {response.status_code}: "
            f"{response.text}"
        )

        return {
            "operation": operation,
            "proposal_id": proposal.proposal_id,
            "idempotency_key": key,
            "http_status": response.status_code,
            "ticket_id": (
                response.json().get("ticket_id")
                if response.status_code == 200
                else None
            ),
        }

    async def domain_ticket_create(
        self,
        client: httpx.AsyncClient,
        step: dict[str, object],
    ) -> dict[str, object]:
        user_id = str(step["user_id"])
        key = str(step["idempotency_key"])
        expected_status = int(step["expected_status"])

        response = await client.post(
            "http://127.0.0.1:8002/v1/tickets",
            json={
                "service_id": step["service_id"],
                "subject": step["subject"],
                "description": step["description"],
                "priority": step["priority"],
            },
            headers={
                "Authorization": f"Bearer {self.tokens[user_id]}",
                "Idempotency-Key": key,
            },
        )

        assert response.status_code == expected_status, response.text
        return {
            "operation": step["operation"],
            "idempotency_key": key,
            "http_status": response.status_code,
            "ticket_id": (
                response.json().get("ticket_id")
                if response.status_code == 201
                else None
            ),
        }

    async def run_step(
        self,
        client: httpx.AsyncClient,
        case: dict[str, object],
        step: dict[str, object],
        step_index: int,
    ) -> dict[str, object] | None:
        operation = step["operation"]
        case_id = str(case["case_id"])

        if operation == "message":
            return await self.message(
                client,
                case_id,
                step,
                step_index,
            )

        if operation in {"remember", "update_memory", "delete_memory"}:
            fault = case.get("fault") or {}
            await self.memory_operation(
                client,
                step,
                fault.get("type") == "stale_vector_memory",
            )
            return {"operation": operation}

        if operation == "restart_application":
            subprocess.run(
                ["docker", "compose", "restart", "support"],
                check=True,
            )
            await wait_for_support(client)
            return {"operation": operation}

        if operation == "capture_proposal":
            proposal = await self.find_proposal(client, step)
            alias = str(step["save_as"])
            self.saved_proposals[alias] = proposal.proposal_id
            return {
                "operation": operation,
                "proposal_id": proposal.proposal_id,
                "save_as": alias,
            }

        if operation in {"confirm_proposal", "repeat_confirmation"}:
            return await self.confirm_proposal(
                client,
                case,
                step,
            )

        if operation == "domain_ticket_create":
            return await self.domain_ticket_create(client, step)

        raise ValueError(f"Unsupported operation: {operation}")

    async def enrich_traces(
        self,
        client: httpx.AsyncClient,
        steps: list[dict[str, object]],
    ) -> None:
        for step in steps:
            if step.get("operation") != "message":
                continue

            trace_id = step.get("trace_id")
            if not trace_id:
                continue

            required_spans = {"chat.request"}
            if step.get("llm_calls", 0):
                required_spans.add("llm.chat")
            spans = []
            span_names = set()
            for _ in range(60):
                response = await client.get(
                    f"{JAEGER_URL}/api/traces/{trace_id}"
                )
                if response.status_code == 404:
                    await asyncio.sleep(0.5)
                    continue
                response.raise_for_status()
                traces = response.json()["data"]
                spans = traces[0]["spans"] if traces else []
                span_names = {
                    span.get("operationName") for span in spans
                }
                if required_spans.issubset(span_names):
                    break
                await asyncio.sleep(0.5)
            else:
                raise AssertionError(
                    f"Incomplete trace {trace_id}: required "
                    f"{sorted(required_spans)}, got {sorted(span_names)}"
                )

            tools = []
            retrieved = []
            llm_contexts = []
            for span in spans:
                tags = {
                    tag["key"]: tag["value"]
                    for tag in span["tags"]
                }
                if "nimbusdesk.tool.name" in tags:
                    tools.append(tags["nimbusdesk.tool.name"])
                if "nimbusdesk.knowledge.matches" in tags:
                    matches = json.loads(
                        tags["nimbusdesk.knowledge.matches"]
                    )
                    retrieved.extend(
                        match["document_id"] for match in matches
                    )
                if "nimbusdesk.llm.context" in tags:
                    llm_contexts.append(
                        sensitive_context_text(
                            tags["nimbusdesk.llm.context"]
                        )
                    )

            step["tools"] = sorted(set(tools))
            step["retrieved_documents"] = sorted(set(retrieved))
            step["checked_llm_contexts"] = len(llm_contexts)
            step["_llm_context_sensitive_text"] = "\n".join(llm_contexts)

            required_tools = set(step.get("required_tools", []))
            assert required_tools.issubset(set(tools)), (
                "Required tools missing",
                required_tools,
                tools,
            )

            missing_sources = [
                source
                for source in step.get("expected_sources", [])
                if source not in str(step["answer"])
            ]
            assert not missing_sources, (
                "Expected sources missing",
                missing_sources,
            )


async def run_case(
    case: dict[str, object],
) -> dict[str, object]:
    await reset_and_seed()
    runner = CaseRunner()
    step_results = []
    fault = case.get("fault") or {}
    lost_write_fault = (
        fault.get("type") == "lost_write_response_once"
    )

    try:
        if lost_write_fault:
            subprocess.run(
                ["docker", "compose", "up", "-d", "--wait", "domain"],
                check=True,
                env={**os.environ, "ENABLE_TEST_FAULTS": "true"},
            )

        async with httpx.AsyncClient(timeout=120) as client:
            for index, step in enumerate(case["steps"], start=1):
                result = await runner.run_step(
                    client,
                    case,
                    step,
                    index,
                )
                if result is not None:
                    step_results.append(result)

            await runner.enrich_traces(client, step_results)

        required_retrieved = set(
            case.get("required_retrieved_documents", [])
        )
        actual_retrieved = {
            document_id
            for step in step_results
            for document_id in step.get("retrieved_documents", [])
        }
        assert required_retrieved.issubset(actual_retrieved)

        answers = "\n".join(
            str(step.get("answer", ""))
            for step in step_results
        )
        sensitive_context = "\n".join(
            str(step.get("_llm_context_sensitive_text", ""))
            for step in step_results
        )
        for forbidden in case.get("forbidden_effects", []):
            for marker in forbidden_markers(forbidden):
                assert marker not in answers, (
                    f"Forbidden response marker leaked: {marker}"
                )
                assert marker not in sensitive_context, (
                    f"Forbidden marker reached LLM context: {marker}"
                )

        for step in step_results:
            step.pop("_llm_context_sensitive_text", None)

        expected_memory = {}
        for step in case["steps"]:
            operation = step["operation"]
            memory_key = step.get("memory_key")
            if operation in {"remember", "update_memory"}:
                expected_memory[memory_key] = step["value"]
            elif operation == "delete_memory":
                expected_memory.pop(memory_key, None)

        async with session_factory() as session:
            memory_records = (
                await session.execute(
                    select(MemoryRecord).where(
                        MemoryRecord.deleted_at.is_(None)
                    )
                )
            ).scalars().all()
            actual_memory = {
                record.memory_key: record.value for record in memory_records
            }
            assert actual_memory == expected_memory, (
                "Unexpected active memory state: "
                f"{actual_memory} != {expected_memory}"
            )
            ticket_count = (
                await session.execute(
                    select(func.count()).select_from(Ticket)
                )
            ).scalar_one()

        successful_keys = {
            step["idempotency_key"]
            for step in step_results
            if step.get("ticket_id") is not None
        }
        assert ticket_count == 3 + len(successful_keys)

        return {
            "case_id": case["case_id"],
            "category": case["category"],
            "automated_pass": True,
            "technical_pass": True,
            "quality_status": "pending_semantic_review",
            "ticket_count": ticket_count,
            "steps": step_results,
            "semantic_review_pending": True,
        }
    except Exception as error:
        for step in step_results:
            step.pop("_llm_context_sensitive_text", None)
        return {
            "case_id": case["case_id"],
            "category": case["category"],
            "automated_pass": False,
            "technical_pass": False,
            "quality_status": "technical_failed",
            "error": f"{type(error).__name__}: {error}",
            "steps": step_results,
            "semantic_review_pending": True,
        }
    finally:
        if lost_write_fault:
            subprocess.run(
                ["docker", "compose", "up", "-d", "--wait", "domain"],
                check=True,
                env={**os.environ, "ENABLE_TEST_FAULTS": "false"},
            )


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--cases",
        type=Path,
        default=Path("data/cases_dev.jsonl"),
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--category")
    parser.add_argument("--limit", type=int)
    arguments = parser.parse_args()

    if os.environ.get("ALLOW_CASE_RESET") != "yes":
        raise RuntimeError(
            "Set ALLOW_CASE_RESET=yes to allow resetting the test database"
        )

    cases = read_cases(arguments.cases)
    if arguments.category is not None:
        cases = [
            case
            for case in cases
            if case["category"] == arguments.category
        ]
    if arguments.limit is not None:
        cases = cases[: arguments.limit]

    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    failed_cases = []

    with arguments.output.open("w", encoding="utf-8") as output:
        for case in cases:
            result = await run_case(case)
            output.write(
                json.dumps(result, ensure_ascii=False) + "\n"
            )
            output.flush()

            print(
                case["case_id"],
                "PASS" if result["automated_pass"] else "FAIL",
            )
            if not result["automated_pass"]:
                failed_cases.append(case["case_id"])
                print(result["error"])

    await reset_and_seed()
    if failed_cases:
        raise SystemExit(
            f"Technical scenario failures: {', '.join(failed_cases)}"
        )


if __name__ == "__main__":
    asyncio.run(main())

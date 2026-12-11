import argparse
import asyncio
import json
from pathlib import Path

import httpx

from nimbusdesk_support.database import session_factory
from nimbusdesk_support.models import SupportRequest


JAEGER_URL = "http://127.0.0.1:16686"


async def export_trace(
    trace_id: str,
    output: Path,
    required_spans: set[str],
    timeout_seconds: float = 30,
) -> dict[str, object]:
    async with httpx.AsyncClient(timeout=5) as client:
        names = set()
        for _ in range(int(timeout_seconds * 2)):
            response = await client.get(f"{JAEGER_URL}/api/traces/{trace_id}")
            if response.status_code == 404:
                await asyncio.sleep(0.5)
                continue
            response.raise_for_status()
            payload = response.json()
            traces = payload["data"]
            spans = traces[0]["spans"] if traces else []
            names = {span.get("operationName") for span in spans}
            if required_spans.issubset(names):
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                return {
                    "status": "passed",
                    "trace_id": trace_id,
                    "spans": len(spans),
                    "required_spans": sorted(required_spans),
                    "output": str(output),
                }
            await asyncio.sleep(0.5)

    raise RuntimeError(
        f"Trace {trace_id} is incomplete: required {sorted(required_spans)}, "
        f"got {sorted(names)}"
    )


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--trace-id")
    parser.add_argument("--request-id")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--require-span", action="append", default=[])
    parser.add_argument("--expected-state")
    arguments = parser.parse_args()

    trace_id = arguments.trace_id
    if arguments.request_id:
        async with session_factory() as session:
            request = await session.get(SupportRequest, arguments.request_id)
            assert request is not None, "Support request not found"
            if arguments.expected_state:
                assert request.state == arguments.expected_state, (
                    f"Unexpected request state: {request.state}; "
                    f"error={request.error_code}"
                )
            trace_id = request.trace_id
    if not trace_id:
        parser.error("Specify --trace-id or --request-id")

    required_spans = set(arguments.require_span or ["chat.request"])
    result = await export_trace(
        trace_id,
        arguments.output,
        required_spans,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())

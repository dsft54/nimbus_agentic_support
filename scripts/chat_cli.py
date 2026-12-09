import argparse
import asyncio
import uuid

import httpx

from nimbusdesk_support.config import get_settings
from scripts.run_cases import parse_sse

SUPPORT_URL = "http://127.0.0.1:8000"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="nimbusdesk-chat")
    parser.add_argument("--user", default="alice")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("new")

    send = subparsers.add_parser("send")
    send.add_argument("conversation_id")
    send.add_argument("text")
    send.add_argument("--key", default=None)

    remember = subparsers.add_parser("remember")
    remember.add_argument("key")
    remember.add_argument("value")

    forget = subparsers.add_parser("forget")
    forget.add_argument("key")

    confirm = subparsers.add_parser("confirm")
    confirm.add_argument("proposal_id")
    confirm.add_argument("key")
    return parser


async def main() -> None:
    arguments = build_parser().parse_args()
    tokens = {
        user_id: token
        for token, user_id in get_settings().auth_tokens.items()
    }
    token = tokens[arguments.user]
    headers = {"Authorization": f"Bearer {token}"}

    async with httpx.AsyncClient(timeout=180) as client:
        if arguments.command == "new":
            response = await client.post(
                f"{SUPPORT_URL}/v1/conversations",
                headers=headers,
            )
            response.raise_for_status()
            print(response.json()["conversation_id"])
            return

        if arguments.command == "send":
            key = arguments.key or f"cli-{uuid.uuid4().hex}"
            async with client.stream(
                "POST",
                (
                    f"{SUPPORT_URL}/v1/conversations/"
                    f"{arguments.conversation_id}/messages"
                ),
                json={"text": arguments.text},
                headers={**headers, "Idempotency-Key": key},
            ) as response:
                response.raise_for_status()
                raw = "\n".join(
                    [line async for line in response.aiter_lines()]
                )

            events, answer = parse_sse(raw)
            print(answer)
            for event in events:
                if event["event"] == "request_started":
                    print("request_id:", event["data"]["request_id"])
                elif event["event"] == "error":
                    print("error:", event["data"])
            return

        if arguments.command == "remember":
            response = await client.put(
                f"{SUPPORT_URL}/v1/memory/{arguments.key}",
                json={"value": arguments.value},
                headers=headers,
            )
            response.raise_for_status()
            print(response.json())
            return

        if arguments.command == "forget":
            response = await client.delete(
                f"{SUPPORT_URL}/v1/memory/{arguments.key}",
                headers=headers,
            )
            response.raise_for_status()
            print("deleted")
            return

        if arguments.command == "confirm":
            response = await client.post(
                f"{SUPPORT_URL}/v1/proposals/{arguments.proposal_id}/confirm",
                headers={**headers, "Idempotency-Key": arguments.key},
            )
            response.raise_for_status()
            print(response.json())
            return

        raise ValueError(arguments.command)


if __name__ == "__main__":
    asyncio.run(main())

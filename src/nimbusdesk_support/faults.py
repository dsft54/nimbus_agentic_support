from starlette.types import ASGIApp, Message, Receive, Scope, Send

from nimbusdesk_support.config import get_settings


class LostWriteResponseMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope["headers"])
        should_interrupt = (
            get_settings().enable_test_faults
            and scope["method"] == "POST"
            and scope["path"] == "/v1/tickets"
            and headers.get(b"x-test-fault")
            == b"lost_write_response_once"
        )

        if not should_interrupt:
            await self.app(scope, receive, send)
            return

        async def interrupt_response(message: Message) -> None:
            if message["type"] == "http.response.start":
                raise ConnectionResetError("Injected lost write response")
            await send(message)

        await self.app(scope, receive, interrupt_response)

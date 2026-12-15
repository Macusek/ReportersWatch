"""Bound the small JSON login request before FastAPI parses credentials."""

from urllib.parse import urlsplit

from starlette.responses import JSONResponse


class HttpSafetyMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers", []))
        if scope["method"] in ("POST", "PUT") and b"origin" in headers:
            origin = urlsplit(headers[b"origin"].decode("latin1"))
            if origin.netloc.encode("latin1") != headers.get(b"host", b""):
                return await JSONResponse({"detail": "Niedozwolone źródło żądania."}, 403)(
                    scope, receive, send
                )
        small_mutation = scope["method"] in ("POST", "PUT") and scope["path"] != "/jobs"
        if scope["path"] == "/auth/login" or small_mutation:
            limit = 16384 if scope["path"] == "/auth/login" else 131072
            body = bytearray()
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                body.extend(message.get("body", b""))
                if len(body) > limit:
                    return await JSONResponse({"detail": "Żądanie jest zbyt duże."}, 413)(
                        scope, receive, send
                    )
                if not message.get("more_body", False):
                    break
            sent = False
            original_receive = receive

            async def buffered_receive():
                nonlocal sent
                if not sent:
                    sent = True
                    return {"type": "http.request", "body": bytes(body), "more_body": False}
                return await original_receive()

            receive = buffered_receive

        async def safe_send(message):
            if message["type"] == "http.response.start":
                values = list(message.get("headers", []))
                values = [(k, v) for k, v in values if k.lower() != b"cache-control"]
                values.append((b"cache-control", b"private, no-store"))
                message = {**message, "headers": values}
            await send(message)

        return await self.app(scope, receive, safe_send)

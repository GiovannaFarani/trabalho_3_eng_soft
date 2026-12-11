
import json
import logging
import time
import uuid
from contextvars import ContextVar

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

CORRELATION_ID_HEADER = "X-Correlation-ID"
correlation_id_ctx: ContextVar[str] = ContextVar("correlation_id", default="")

logger = logging.getLogger("veridt.http")


def get_correlation_id() -> str:
    return correlation_id_ctx.get()


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        cid = request.headers.get(CORRELATION_ID_HEADER) or str(uuid.uuid4())
        token = correlation_id_ctx.set(cid)
        request.state.correlation_id = cid
        start = time.perf_counter()

        try:
            response = await call_next(request)
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            log_payload = {
                "correlationId": cid,
                "method": request.method,
                "path": request.url.path,
                "organization_id": getattr(request.state, "organization_id", None),
                "actor_user_id": getattr(request.state, "actor_user_id", None),
                "actor_role": getattr(request.state, "actor_role", None),
                "duration_ms": duration_ms,
            }
            logger.info(json.dumps(log_payload, ensure_ascii=False))
            correlation_id_ctx.reset(token)

        response.headers[CORRELATION_ID_HEADER] = cid
        return response

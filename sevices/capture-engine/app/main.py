from contextlib import asynccontextmanager
import logging
import os
import uuid
import jwt
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.capture.engine import build_capture_engine_from_env
from app.capture.routes import router as capture_router
from app.capture.storage import build_artifact_storage_from_env
from app.db import Database, TenantConnectionRouter

load_dotenv()

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("capture-engine")


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(app_instance: FastAPI):
        yield
        engine = getattr(app_instance.state, "capture_engine", None)
        if engine is not None:
            logger.info("Shutting down capture engine and closing active browser sessions...")
            engine.close_all()

    app = FastAPI(title="Veridt - Capture Engine Service", version="1.0.0", lifespan=lifespan)

    primary_dsn = (os.getenv("DATABASE_URL") or "").strip() or (
        "postgresql://veridt:veridt_password@localhost:5432/veridt_db"
    )
    dedicated_dsn = (os.getenv("DEDICATED_DATABASE_URL") or "").strip()

    logger.info("Initializing primary database connection pool...")
    primary_db = Database(primary_dsn)
    if dedicated_dsn:
        logger.info("Initializing dedicated database connection pool...")
        dedicated_db = Database(dedicated_dsn)
    else:
        logger.info("DEDICATED_DATABASE_URL not set; falling back to primary database pool.")
        dedicated_db = primary_db
    app.state.db_router = TenantConnectionRouter(primary_db, dedicated_db)
    artifact_storage = build_artifact_storage_from_env()
    app.state.capture_engine = build_capture_engine_from_env(artifact_storage)

    @app.middleware("http")
    async def auth_and_correlation_middleware(request: Request, call_next):
        cid = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
        request.state.correlation_id = cid

        if request.url.path == "/health" or request.method == "OPTIONS":
            response = await call_next(request)
            response.headers["X-Correlation-ID"] = cid
            return response

        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return JSONResponse(status_code=401, content={"detail": "Token não fornecido."})

        token = auth_header.split(" ", 1)[1]
        try:
            payload = jwt.decode(
                token,
                os.getenv("JWT_SECRET", "troque-por-um-segredo-forte"),
                algorithms=[os.getenv("JWT_ALGORITHM", "HS256")],
            )
            request.state.user = payload
        except jwt.PyJWTError:
            return JSONResponse(status_code=401, content={"detail": "Token inválido ou expirado."})

        response = await call_next(request)
        response.headers["X-Correlation-ID"] = cid
        return response

    origins = [
        o.strip().rstrip("/")
        for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")
        if o.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["*"],
        allow_headers=["*"],
        allow_credentials=True,
    )

    @app.get("/health")
    def health():
        return {"status": "ok", "service": "capture-engine"}

    app.include_router(capture_router)
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "3003"))
    logger.info("Starting capture-engine on 0.0.0.0:%s", port)
    uvicorn.run(app, host="0.0.0.0", port=port)

from contextlib import asynccontextmanager
import logging
import os
import threading

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.dependencies import get_tenant_router, get_token_verifier, get_worm_storage
from app.evidence.pipeline_handler import CaptureFinishedHandler
from app.evidence.report_generator import ForensicReportGenerator
from app.evidence.sealer import CryptographicSealer
from app.evidence.zip_packager import EvidenceZipPackager
from app.logging_config import configure_logging
from app.middleware.correlation_id import CorrelationIdMiddleware
from app.notifications.email_sender import EmailSender
from app.notifications.password_recovery_handler import PasswordRecoveryHandler
from app.notifications.rabbitmq_consumer import EventHandlerRegistry, RabbitMQConsumer
from app.notifications.templates import (
    CreditPurchaseEmailTemplate,
    OrganizationInviteEmailTemplate,
    ScreenshotCaptureEmailTemplate,
    VideoRecordingEmailTemplate,
)
from app.records.routes import router as records_router
from app.security import auth

logger = logging.getLogger(__name__)

DEFAULT_CORS_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"


def _parse_cors_origins() -> list[str]:
    raw = os.getenv("CORS_ORIGINS", DEFAULT_CORS_ORIGINS)
    return [origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip()]


def _is_embedded_consumer_enabled() -> bool:
    return os.getenv("ENABLE_EMBEDDED_CONSUMER", "false").strip().lower() in {
        "1",
        "true",
        "yes",
    }


def build_event_registry() -> EventHandlerRegistry:
    settings = get_settings()
    email_sender = EmailSender(
        host=settings.smtp_host,
        port=settings.smtp_port,
        username=settings.smtp_user,
        password=settings.smtp_password,
        sender=settings.smtp_from,
    )
    password_handler = PasswordRecoveryHandler(
        email_sender=email_sender,
        frontend_reset_url=settings.frontend_reset_url,
    )
    video_template = VideoRecordingEmailTemplate(email_sender)

    capture_finished_handler = CaptureFinishedHandler(
        tenant_router=get_tenant_router(),
        storage=get_worm_storage(),
        sealer=CryptographicSealer(
            tsa_url=settings.tsa_server_url,
            tsa_timeout=settings.tsa_timeout_seconds,
            cert_path=settings.pades_cert_path,
            key_path=settings.pades_key_path,
            key_passphrase=settings.pades_key_passphrase,
        ),
        report_generator=ForensicReportGenerator(),
        zip_packager=EvidenceZipPackager(),
        video_email_template=video_template,
        frontend_base_url=settings.frontend_base_url,
    )

    registry = EventHandlerRegistry(default_handler=password_handler)
    registry.register("password_recovery", password_handler)
    registry.register("credit_purchase_confirmed", CreditPurchaseEmailTemplate(email_sender))
    registry.register("screenshot_captured", ScreenshotCaptureEmailTemplate(email_sender))
    registry.register("organization_member_invited", OrganizationInviteEmailTemplate(email_sender))
    registry.register("capture_finished", capture_finished_handler)
    registry.register("evidence_sealed", video_template)
    return registry


def _run_consumer_loop(stop_event: threading.Event) -> None:
    try:
        settings = get_settings()
        registry = build_event_registry()
    except Exception:
        logger.exception("Falha ao carregar configurações do consumidor RabbitMQ.")
        return

    consumer = RabbitMQConsumer(
        rabbitmq_url=settings.rabbitmq_url,
        registry=registry,
    )

    while not stop_event.is_set():
        try:
            logger.info("Iniciando consumidor embutido do Evidence & Notification Service.")
            consumer.start()
        except Exception:
            logger.exception("Consumidor RabbitMQ interrompido; tentando reconectar em 5s.")
            stop_event.wait(5)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging("evidence-service")
    stop_event = threading.Event()
    if _is_embedded_consumer_enabled():
        thread = threading.Thread(
            target=_run_consumer_loop,
            args=(stop_event,),
            name="evidence-notification-consumer",
            daemon=True,
        )
        thread.start()
    try:
        yield
    finally:
        stop_event.set()


app = FastAPI(
    title="Evidence & Notification Service",
    description="Serviço de Custódia, Selagem Jurídica, PDF Forense, ZIP e Notificações do Veridt",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(CorrelationIdMiddleware)

cors_origins = _parse_cors_origins()
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials="*" not in cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Correlation-ID"],
)

app.dependency_overrides[auth.get_token_verifier] = get_token_verifier
app.include_router(records_router)


@app.get("/")
def inicio():
    return {"mensagem": "Evidence & Notification Service funcionando!"}


@app.get("/health")
def verificar_saude():
    return {"status": "Online"}
import os
from dataclasses import dataclass
from functools import lru_cache
from dotenv import load_dotenv

load_dotenv()


class ConfigError(RuntimeError):
    """Variável de ambiente obrigatória ausente ou inválida."""


def _required(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise ConfigError(f"Variável de ambiente obrigatória ausente: {name}")
    return value


from typing import Optional


@dataclass(frozen=True)
class Settings:
    service_name: str
    database_url: str
    dedicated_database_url: str
    deployment_mode: str
    enable_payment_gateway: bool
    billing_gateway_enabled: bool
    jwt_secret: str
    jwt_algorithm: str
    rabbitmq_url: str
    password_recovery_queue: str
    events_queue: str
    reset_token_ttl_minutes: int
    jwt_expires_minutes: int
    cors_origins: tuple
    payment_webhook_secret: str
    pix_key: str
    mercado_pago_access_token: Optional[str]
    mercado_pago_api_base_url: str
    frontend_base_url: str


def _parse_bool(raw: Optional[str], default: bool = True) -> bool:
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def load_settings() -> Settings:
    try:
        ttl = int(os.getenv("RESET_TOKEN_TTL_MINUTES", "15"))
        jwt_ttl = int(os.getenv("JWT_EXPIRES_MINUTES", "60"))
    except ValueError as exc:
        raise ConfigError("TTL deve ser um número inteiro") from exc

    raw_origins = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    origins = tuple(o.strip().rstrip("/") for o in raw_origins.split(",") if o.strip())

    # Suporta BILLING_GATEWAY_ENABLED (ADR-015/019) e fallback ENABLE_PAYMENT_GATEWAY
    raw_billing_flag = os.getenv("BILLING_GATEWAY_ENABLED")
    if raw_billing_flag is None:
        raw_billing_flag = os.getenv("ENABLE_PAYMENT_GATEWAY")
    billing_enabled = _parse_bool(raw_billing_flag, default=True)

    mp_token = (os.getenv("MERCADO_PAGO_ACCESS_TOKEN") or "").strip() or None

    return Settings(
        service_name=os.getenv("SERVICE_NAME", "core-service"),
        database_url=_required("DATABASE_URL"),
        dedicated_database_url=os.getenv(
            "DEDICATED_DATABASE_URL",
            "postgresql://veridt:veridt_password@localhost:5433/veridt_dedicated",
        ),
        deployment_mode=os.getenv("DEPLOYMENT_MODE", "SAAS").upper(),
        enable_payment_gateway=billing_enabled,
        billing_gateway_enabled=billing_enabled,
        jwt_secret=_required("JWT_SECRET"),
        jwt_algorithm=os.getenv("JWT_ALGORITHM", "HS256"),
        rabbitmq_url=os.getenv("RABBITMQ_URL", "amqp://veridt:veridt_password@localhost:5672/"),
        password_recovery_queue=os.getenv("PASSWORD_RECOVERY_QUEUE", "password_recovery_queue"),
        events_queue=os.getenv("EVENTS_QUEUE", "veridt_events_queue"),
        reset_token_ttl_minutes=ttl,
        jwt_expires_minutes=jwt_ttl,
        cors_origins=origins,
        payment_webhook_secret=os.getenv(
            "PAYMENT_WEBHOOK_SECRET", "veridt-webhook-secret-dev"
        ),
        pix_key=os.getenv("VERIDT_PIX_KEY", "pix@veridt.com.br"),
        mercado_pago_access_token=mp_token,
        mercado_pago_api_base_url=os.getenv(
            "MERCADO_PAGO_API_BASE_URL", "https://api.mercadopago.com"
        ).rstrip("/"),
        frontend_base_url=os.getenv("FRONTEND_BASE_URL", "http://localhost:5173").rstrip("/"),
    )


@lru_cache
def get_settings() -> Settings:
    return load_settings()

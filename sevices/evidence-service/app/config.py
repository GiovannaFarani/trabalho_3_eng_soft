import json
import os
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Dict, Optional

from dotenv import load_dotenv

load_dotenv()


class ConfigError(RuntimeError):
    """Variável de ambiente obrigatória ausente ou malformada."""


def _required(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise ConfigError(f"Variável de ambiente obrigatória ausente: {name}")
    return value


def _parse_silo_urls(raw: str) -> Dict[str, str]:
    if not raw or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ConfigError("DEDICATED_SILO_URLS deve ser um objeto JSON chave->DSN.")
        return {str(k): str(v) for k, v in parsed.items()}
    except json.JSONDecodeError as exc:
        raise ConfigError("DEDICATED_SILO_URLS contém JSON inválido.") from exc


@dataclass(frozen=True)
class Settings:
    service_name: str
    database_url: str
    dedicated_silo_urls: Dict[str, str] = field(default_factory=dict)
    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    rabbitmq_url: str = "amqp://veridt:veridt_password@localhost:5672/"
    smtp_host: str = "localhost"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "no-reply@veridt.com.br"
    frontend_base_url: str = "http://localhost:5173"
    frontend_reset_url: str = "http://localhost:5173/reset-password"
    # Object Storage WORM (ADR-016)
    s3_endpoint_url: Optional[str] = None
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin"
    s3_region: str = "us-east-1"
    s3_bucket_shared: str = "veridt-evidences"
    s3_worm_retention_days: int = 1825
    s3_presigned_ttl_seconds: int = 900
    # Selagem Criptográfica RFC 3161 + PAdES (ADR-020)
    tsa_server_url: str = "https://freetsa.org/tsr"
    tsa_timeout_seconds: int = 10
    pades_cert_path: Optional[str] = None
    pades_key_path: Optional[str] = None
    pades_key_passphrase: Optional[str] = None


@lru_cache
def get_settings() -> Settings:
    return Settings(
        service_name=os.getenv("SERVICE_NAME", "evidence-service"),
        database_url=_required("DATABASE_URL"),
        dedicated_silo_urls=_parse_silo_urls(os.getenv("DEDICATED_SILO_URLS", "{}")),
        jwt_secret=_required("JWT_SECRET"),
        jwt_algorithm=os.getenv("JWT_ALGORITHM", "HS256"),
        rabbitmq_url=os.getenv(
            "RABBITMQ_URL",
            "amqp://veridt:veridt_password@localhost:5672/",
        ),
        smtp_host=os.getenv("SMTP_HOST", "localhost"),
        smtp_port=int(os.getenv("SMTP_PORT", "587")),
        smtp_user=os.getenv("SMTP_USER", ""),
        smtp_password=os.getenv("SMTP_PASSWORD", ""),
        smtp_from=os.getenv("SMTP_FROM", "no-reply@veridt.com.br"),
        frontend_base_url=os.getenv("FRONTEND_BASE_URL", "http://localhost:5173").rstrip("/"),
        frontend_reset_url=os.getenv(
            "FRONTEND_RESET_URL",
            "http://localhost:5173/reset-password",
        ),
        s3_endpoint_url=os.getenv("S3_ENDPOINT_URL") or None,
        s3_access_key=os.getenv("S3_ACCESS_KEY", "minioadmin"),
        s3_secret_key=os.getenv("S3_SECRET_KEY", "minioadmin"),
        s3_region=os.getenv("S3_REGION", "us-east-1"),
        s3_bucket_shared=os.getenv("S3_BUCKET_SHARED", "veridt-evidences"),
        s3_worm_retention_days=int(os.getenv("S3_WORM_RETENTION_DAYS", "1825")),
        s3_presigned_ttl_seconds=int(os.getenv("S3_PRESIGNED_TTL_SECONDS", "900")),
        tsa_server_url=os.getenv("TSA_SERVER_URL", "https://freetsa.org/tsr"),
        tsa_timeout_seconds=int(os.getenv("TSA_TIMEOUT_SECONDS", "10")),
        pades_cert_path=os.getenv("PADES_CERT_PATH") or None,
        pades_key_path=os.getenv("PADES_KEY_PATH") or None,
        pades_key_passphrase=os.getenv("PADES_KEY_PASSPHRASE") or None,
    )
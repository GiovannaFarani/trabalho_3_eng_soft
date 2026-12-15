"""Composition root: é AQUI (e só aqui) que implementações concretas são ligadas
às abstrações (injeção de dependência)."""
from contextlib import contextmanager
from functools import lru_cache
from typing import Dict, Optional

from fastapi import Depends

from app.config import Settings, get_settings
from app.db import Database, TenantConnectionRouter
from app.messaging.publisher import IMessagePublisher
from app.messaging.rabbitmq_publisher import RabbitMqPublisher
from app.payments.gateway import (
    ContractualNoOpGateway,
    IPaymentGateway,
    MercadoPagoGateway,
    VeridtPixGateway,
)
from app.repositories.billing_repository import PgBillingRepository
from app.repositories.organization_repository import PgOrganizationRepository
from app.repositories.password_reset_repository import PgPasswordResetRepository
from app.repositories.revoked_token_repository import PgRevokedTokenRepository
from app.repositories.user_account_gateway import PgUserAccountGateway
from app.repositories.user_repository import PgUserRepository
from app.repositories.wallet_repository import PgWalletRepository
from app.security import auth
from app.security.jwt_issuer import JwtTokenIssuer
from app.security.password_hasher import BcryptPasswordHasher, IPasswordHasher
from app.security.token_blacklist import ITokenBlacklist, PostgresTokenBlacklist
from app.services.auth_service import AuthService
from app.services.billing_service import BillingService
from app.services.organization_service import OrganizationService
from app.services.password_recovery_service import PasswordRecoveryService
from app.services.wallet_service import WalletService


@lru_cache
def get_database() -> Database:
    return Database(get_settings().database_url)


@lru_cache
def _get_dedicated_database() -> Optional[Database]:
    settings = get_settings()
    if not settings.dedicated_database_url or settings.dedicated_database_url == settings.database_url:
        return None
    try:
        return Database(settings.dedicated_database_url)
    except Exception:
        return None


def _tenant_transaction_factory(primary_db: Database):
    @contextmanager
    def tenant_transaction(organization_id: str):
        router = TenantConnectionRouter(primary_db, _get_dedicated_database())
        target_db = router.get_database_for_tenant(organization_id)
        with target_db.transaction(organization_id=organization_id) as cur:
            yield cur

    return tenant_transaction


def get_token_blacklist(db: Database = Depends(get_database)) -> ITokenBlacklist:
    return PostgresTokenBlacklist(db)


def get_token_verifier(
    settings: Settings = Depends(get_settings),
    blacklist: ITokenBlacklist = Depends(get_token_blacklist),
) -> auth.TokenVerifier:
    return auth.TokenVerifier(settings.jwt_secret, settings.jwt_algorithm, blacklist)


def get_message_publisher(settings: Settings = Depends(get_settings)) -> IMessagePublisher:
    return RabbitMqPublisher(settings.rabbitmq_url)


def get_password_hasher() -> IPasswordHasher:
    return BcryptPasswordHasher()


def _bcrypt_hash(password: str) -> str:
    return get_password_hasher().hash(password)


def get_payment_gateways(
    settings: Settings = Depends(get_settings),
) -> Dict[str, IPaymentGateway]:
    """Registro de gateways intercambiáveis (OCP / DIP - ADR-015 / ADR-019)."""
    return {
        "PIX_VERIDT": VeridtPixGateway(pix_key=settings.pix_key),
        "MERCADO_PAGO": MercadoPagoGateway(
            access_token=settings.mercado_pago_access_token,
            api_base_url=settings.mercado_pago_api_base_url,
            frontend_base_url=settings.frontend_base_url,
        ),
        "CONTRATO": ContractualNoOpGateway(),
    }


def get_password_recovery_service(
    settings: Settings = Depends(get_settings),
    db: Database = Depends(get_database),
    publisher: IMessagePublisher = Depends(get_message_publisher),
) -> PasswordRecoveryService:
    return PasswordRecoveryService(
        users=PgUserAccountGateway(),
        resets=PgPasswordResetRepository(),
        publisher=publisher,
        transaction=db.transaction,
        hash_password=_bcrypt_hash,
        queue_name=settings.password_recovery_queue,
        token_ttl_minutes=settings.reset_token_ttl_minutes,
    )


def get_auth_service(
    settings: Settings = Depends(get_settings),
    db: Database = Depends(get_database),
    hasher: IPasswordHasher = Depends(get_password_hasher),
) -> AuthService:
    return AuthService(
        users=PgUserRepository(),
        revoked_tokens=PgRevokedTokenRepository(),
        hasher=hasher,
        tokens=JwtTokenIssuer(
            settings.jwt_secret, settings.jwt_algorithm, settings.jwt_expires_minutes
        ),
        transaction=db.transaction,
        organizations=PgOrganizationRepository(),
        wallets=PgWalletRepository(),
        tenant_transaction=_tenant_transaction_factory(db),
    )


def get_organization_service(
    settings: Settings = Depends(get_settings),
    db: Database = Depends(get_database),
    publisher: IMessagePublisher = Depends(get_message_publisher),
) -> OrganizationService:
    return OrganizationService(
        organizations=PgOrganizationRepository(),
        users=PgUserRepository(),
        wallets=PgWalletRepository(),
        revoked_tokens=PgRevokedTokenRepository(),
        publisher=publisher,
        transaction=db.transaction,
        events_queue=settings.events_queue,
        frontend_base_url=settings.frontend_base_url,
        tenant_transaction=_tenant_transaction_factory(db),
    )


def get_wallet_service(
    db: Database = Depends(get_database),
) -> WalletService:
    return WalletService(
        wallets=PgWalletRepository(),
        users=PgUserRepository(),
        tenant_transaction=_tenant_transaction_factory(db),
        control_plane_transaction=db.transaction,
    )


def get_billing_service(
    settings: Settings = Depends(get_settings),
    db: Database = Depends(get_database),
    publisher: IMessagePublisher = Depends(get_message_publisher),
    gateways: Dict[str, IPaymentGateway] = Depends(get_payment_gateways),
) -> BillingService:
    return BillingService(
        billing=PgBillingRepository(),
        wallets=PgWalletRepository(),
        organizations=PgOrganizationRepository(),
        gateways=gateways,
        publisher=publisher,
        transaction=db.transaction,
        tenant_transaction=_tenant_transaction_factory(db),
        webhook_secret=settings.payment_webhook_secret,
        billing_gateway_enabled=settings.billing_gateway_enabled,
        events_queue=settings.events_queue,
    )

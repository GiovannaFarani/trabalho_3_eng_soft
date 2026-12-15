"""OrganizationService (NR1 / ADR-018) - camada de REGRAS DE NEGÓCIO (SRP).

Responsabilidade ÚNICA: gestão de organizações e membros (criar organização,
listar/convidar membros, alterar papel e remover membro), com:
  - proteção do último ORG_ADMIN;
  - revogação imediata de tokens (revoked_before) ao alterar papel ou remover membro;
  - publicação de evento `organization_member_invited` na fila RabbitMQ para o
    evidence-service disparar o e-mail de convite.

Este módulo não importa FastAPI, psycopg2 nem pika (verificado em test_architecture.py).
"""
from dataclasses import dataclass
from datetime import datetime, timezone
import logging
from typing import Callable, ContextManager, List, Optional

from app.domain.errors import (
    InvalidOrgRoleError,
    InvalidTenantModeError,
    LastOrgAdminError,
    MemberNotFoundError,
    MessagePublishError,
    OrganizationNotFoundError,
    UserNotFoundError,
)
from app.logging_config import log_event
from app.messaging.publisher import IMessagePublisher
from app.repositories.organization_repository import (
    IOrganizationRepository,
    Organization,
    OrganizationMember,
)
from app.repositories.revoked_token_repository import IRevokedTokenRepository
from app.repositories.user_repository import IUserRepository
from app.repositories.wallet_repository import IWalletRepository

VALID_ORG_ROLES = ("ORG_ADMIN", "RECORDER", "VIEWER")
VALID_TENANT_MODES = ("SHARED_POOL", "DEDICATED_SILO")

_ORG_TYPE_NORMALIZATION = {
    "PERSONAL": "PESSOAL",
    "PESSOAL": "PESSOAL",
    "LAW_FIRM": "ESCRITORIO",
    "ESCRITORIO": "ESCRITORIO",
    "PUBLIC_INSTITUTION": "INSTITUICAO_PUBLICA",
    "INSTITUICAO_PUBLICA": "INSTITUICAO_PUBLICA",
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


@dataclass(frozen=True)
class OrganizationSummary:
    organization: Organization
    credit_balance: int


class OrganizationService:
    def __init__(
        self,
        organizations: IOrganizationRepository,
        users: IUserRepository,
        wallets: IWalletRepository,
        revoked_tokens: IRevokedTokenRepository,
        publisher: IMessagePublisher,
        transaction: Callable[[], ContextManager],
        events_queue: str = "veridt_events_queue",
        frontend_base_url: str = "http://localhost:5173",
        tenant_transaction: Optional[Callable[[str], ContextManager]] = None,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._organizations = organizations
        self._users = users
        self._wallets = wallets
        self._revoked_tokens = revoked_tokens
        self._publisher = publisher
        self._transaction = transaction
        self._events_queue = events_queue
        self._frontend_base_url = frontend_base_url.rstrip("/")
        self._tenant_transaction = tenant_transaction
        self._clock = clock

    def create_organization(
        self,
        actor_user_id: str,
        nome: str,
        tipo: Optional[str] = None,
        tenant_mode: str = "SHARED_POOL",
    ) -> OrganizationSummary:
        clean_name = (nome or "").strip()
        if len(clean_name) < 2:
            raise ValueError("O nome da organização deve ter ao menos 2 caracteres.")

        normalized_mode = (tenant_mode or "SHARED_POOL").strip().upper()
        if normalized_mode not in VALID_TENANT_MODES:
            raise InvalidTenantModeError(
                f"tenant_mode inválido: '{tenant_mode}'. Use SHARED_POOL ou DEDICATED_SILO."
            )

        if tipo:
            normalized_tipo = _ORG_TYPE_NORMALIZATION.get(tipo.strip().upper())
            if not normalized_tipo:
                raise ValueError(
                    "tipo inválido. Use PESSOAL/PERSONAL, ESCRITORIO/LAW_FIRM ou INSTITUICAO_PUBLICA/PUBLIC_INSTITUTION."
                )
        else:
            normalized_tipo = (
                "INSTITUICAO_PUBLICA" if normalized_mode == "DEDICATED_SILO" else "ESCRITORIO"
            )

        db_connection_key = "DEDICATED" if normalized_mode == "DEDICATED_SILO" else "PRIMARY"
        storage_bucket = "veridt-evidences"

        with self._transaction() as cur:
            org = self._organizations.create_organization(
                cur,
                nome=clean_name,
                tipo=normalized_tipo,
                tenancy_mode=normalized_mode,
                db_connection_key=db_connection_key,
                storage_bucket=storage_bucket,
            )
            self._organizations.add_member(cur, org.id, actor_user_id, "ORG_ADMIN")
            self._wallets.create_wallet(cur, org.id, initial_balance=0)

        # Se for DEDICATED_SILO e houver roteador de tenant, inicializa também no silo dedicado.
        if normalized_mode == "DEDICATED_SILO" and self._tenant_transaction is not None:
            with self._tenant_transaction(org.id) as tcur:
                self._wallets.create_wallet(tcur, org.id, initial_balance=0)

        log_event(
            logging.INFO,
            "organization_created",
            organization_id=org.id,
            actor_user_id=actor_user_id,
            tenancy_mode=org.tenancy_mode,
            tipo=org.tipo,
        )
        return OrganizationSummary(organization=org, credit_balance=0)

    def list_members(self, org_id: str) -> List[OrganizationMember]:
        with self._transaction() as cur:
            org = self._organizations.find_by_id(cur, org_id)
            if org is None:
                raise OrganizationNotFoundError("Organização não encontrada.")
            return self._organizations.list_members(cur, org_id)

    def invite_member(
        self,
        org_id: str,
        actor_user_id: str,
        email: str,
        org_role: str,
        correlation_id: Optional[str] = None,
    ) -> OrganizationMember:
        normalized_role = (org_role or "").strip().upper()
        if normalized_role not in VALID_ORG_ROLES:
            raise InvalidOrgRoleError(
                f"Papel organizacional inválido: '{org_role}'. Use ORG_ADMIN, RECORDER ou VIEWER."
            )

        with self._transaction() as cur:
            org = self._organizations.find_by_id(cur, org_id)
            if org is None:
                raise OrganizationNotFoundError("Organização não encontrada.")

            user = self._users.find_by_email(cur, email.strip())
            if user is None:
                raise UserNotFoundError(
                    "Nenhum usuário cadastrado encontrado com o e-mail informado."
                )

            member = self._organizations.add_member(cur, org_id, user.id, normalized_role)

        # Publica evento na fila APÓS o commit (mesmo padrão ADR-007 do PasswordRecoveryService)
        event_payload = {
            "eventType": "organization_member_invited",
            "email": member.email,
            "nome": member.nome_completo,
            "organizationId": org.id,
            "organization_id": org.id,
            "organizationName": org.nome,
            "orgRole": member.org_role,
            "loginUrl": f"{self._frontend_base_url}/login",
            "correlationId": correlation_id,
        }
        try:
            self._publisher.publish(
                self._events_queue,
                event_payload,
                correlation_id=correlation_id,
            )
            log_event(
                logging.INFO,
                "organization_member_invited_event_published",
                organization_id=org.id,
                actor_user_id=actor_user_id,
                target_user_id=member.user_id,
                org_role=member.org_role,
            )
        except MessagePublishError as exc:
            log_event(
                logging.ERROR,
                "organization_member_invited_publish_failed",
                organization_id=org.id,
                actor_user_id=actor_user_id,
                target_user_id=member.user_id,
                error=str(exc),
            )

        return member

    def update_member_role(
        self,
        org_id: str,
        actor_user_id: str,
        target_user_id: str,
        new_role: str,
    ) -> OrganizationMember:
        normalized_role = (new_role or "").strip().upper()
        if normalized_role not in VALID_ORG_ROLES:
            raise InvalidOrgRoleError(
                f"Papel organizacional inválido: '{new_role}'. Use ORG_ADMIN, RECORDER ou VIEWER."
            )

        revoked_at = self._clock()
        with self._transaction() as cur:
            member = self._organizations.find_member(cur, org_id, target_user_id)
            if member is None:
                raise MemberNotFoundError("Membro não encontrado nesta organização.")

            if member.org_role == "ORG_ADMIN" and normalized_role != "ORG_ADMIN":
                if self._organizations.count_admins(cur, org_id) <= 1:
                    raise LastOrgAdminError(
                        "A organização deve manter pelo menos um administrador (ORG_ADMIN)."
                    )

            updated = self._organizations.update_member_role(
                cur, org_id, target_user_id, normalized_role
            )
            assert updated is not None
            # Revoga imediatamente tokens anteriores do membro nesta organização (ADR-005 / NR1)
            self._revoked_tokens.revoke_user_org(cur, target_user_id, org_id, revoked_at)

        log_event(
            logging.INFO,
            "organization_member_role_updated",
            organization_id=org_id,
            actor_user_id=actor_user_id,
            target_user_id=target_user_id,
            previous_role=member.org_role,
            new_role=updated.org_role,
        )
        return updated

    def remove_member(
        self,
        org_id: str,
        actor_user_id: str,
        target_user_id: str,
    ) -> None:
        revoked_at = self._clock()
        with self._transaction() as cur:
            member = self._organizations.find_member(cur, org_id, target_user_id)
            if member is None:
                raise MemberNotFoundError("Membro não encontrado nesta organização.")

            if member.org_role == "ORG_ADMIN":
                if self._organizations.count_admins(cur, org_id) <= 1:
                    raise LastOrgAdminError(
                        "Não é possível remover o último administrador (ORG_ADMIN) da organização."
                    )

            self._organizations.remove_member(cur, org_id, target_user_id)
            # Corta imediatamente o acesso de tokens ativos do membro removido (ADR-005 / NR1)
            self._revoked_tokens.revoke_user_org(cur, target_user_id, org_id, revoked_at)

        log_event(
            logging.INFO,
            "organization_member_removed",
            organization_id=org_id,
            actor_user_id=actor_user_id,
            target_user_id=target_user_id,
        )

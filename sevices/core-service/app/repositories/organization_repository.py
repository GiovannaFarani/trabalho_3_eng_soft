"""OrganizationRepository (NR1 / ADR-018) - camada de DADOS (SRP).

Responsabilidade ÚNICA: executar SQL nas tabelas `organizations` e
`organization_memberships`. Regras de negócio (validação de papel, proteção do
último ORG_ADMIN, publicação de e-mail, revogação de tokens) ficam em
OrganizationService / AuthService.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional

from psycopg2 import errors as pg_errors

from app.domain.errors import MemberAlreadyExistsError


@dataclass(frozen=True)
class Organization:
    id: str
    nome: str
    tipo: str
    tenancy_mode: str
    db_connection_key: str
    storage_bucket: str
    created_at: Optional[datetime] = None


@dataclass(frozen=True)
class OrganizationMember:
    user_id: str
    organization_id: str
    nome_completo: str
    email: str
    tipo_perfil: str
    numero_oab: Optional[str]
    org_role: str
    joined_at: Optional[datetime] = None


@dataclass(frozen=True)
class UserOrganizationContext:
    org_id: str
    org_name: str
    org_tipo: str
    org_role: str
    tenant_mode: str


class IOrganizationRepository(ABC):
    @abstractmethod
    def create_organization(
        self,
        cur,
        nome: str,
        tipo: str,
        tenancy_mode: str,
        db_connection_key: str = "PRIMARY",
        storage_bucket: str = "veridt-evidences",
    ) -> Organization: ...

    @abstractmethod
    def find_by_id(self, cur, org_id: str) -> Optional[Organization]: ...

    @abstractmethod
    def add_member(
        self, cur, org_id: str, user_id: str, org_role: str
    ) -> OrganizationMember: ...

    @abstractmethod
    def list_members(self, cur, org_id: str) -> List[OrganizationMember]: ...

    @abstractmethod
    def find_member(
        self, cur, org_id: str, user_id: str
    ) -> Optional[OrganizationMember]: ...

    @abstractmethod
    def update_member_role(
        self, cur, org_id: str, user_id: str, org_role: str
    ) -> Optional[OrganizationMember]: ...

    @abstractmethod
    def remove_member(self, cur, org_id: str, user_id: str) -> bool: ...

    @abstractmethod
    def count_admins(self, cur, org_id: str) -> int: ...

    @abstractmethod
    def find_primary_context_for_user(
        self, cur, user_id: str
    ) -> Optional[UserOrganizationContext]: ...


def _to_org(row) -> Organization:
    return Organization(
        id=str(row["id"]),
        nome=row["nome"],
        tipo=row["tipo"],
        tenancy_mode=row["tenancy_mode"],
        db_connection_key=row["db_connection_key"],
        storage_bucket=row["storage_bucket"],
        created_at=row.get("created_at"),
    )


def _to_member(row) -> OrganizationMember:
    return OrganizationMember(
        user_id=str(row["user_id"]),
        organization_id=str(row["organization_id"]),
        nome_completo=row["nome_completo"],
        email=row["email"],
        tipo_perfil=row["tipo_perfil"],
        numero_oab=row.get("numero_oab"),
        org_role=row["org_role"],
        joined_at=row.get("joined_at"),
    )


class PgOrganizationRepository(IOrganizationRepository):
    def create_organization(
        self,
        cur,
        nome: str,
        tipo: str,
        tenancy_mode: str,
        db_connection_key: str = "PRIMARY",
        storage_bucket: str = "veridt-evidences",
    ) -> Organization:
        cur.execute(
            """
            INSERT INTO organizations (nome, tipo, tenancy_mode, db_connection_key, storage_bucket)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id, nome, tipo, tenancy_mode, db_connection_key, storage_bucket, created_at
            """,
            (nome, tipo, tenancy_mode, db_connection_key, storage_bucket),
        )
        return _to_org(cur.fetchone())

    def find_by_id(self, cur, org_id: str) -> Optional[Organization]:
        cur.execute(
            """
            SELECT id, nome, tipo, tenancy_mode, db_connection_key, storage_bucket, created_at
            FROM organizations
            WHERE id = %s
            """,
            (org_id,),
        )
        row = cur.fetchone()
        return _to_org(row) if row else None

    def add_member(
        self, cur, org_id: str, user_id: str, org_role: str
    ) -> OrganizationMember:
        if self.find_member(cur, org_id, user_id) is not None:
            raise MemberAlreadyExistsError("Usuário já é membro desta organização.")
        cur.execute("SAVEPOINT add_org_member")
        try:
            cur.execute(
                """
                INSERT INTO organization_memberships (organization_id, user_id, org_role)
                VALUES (%s, %s, %s)
                """,
                (org_id, user_id, org_role),
            )
        except pg_errors.UniqueViolation as exc:
            cur.execute("ROLLBACK TO SAVEPOINT add_org_member")
            raise MemberAlreadyExistsError("Usuário já é membro desta organização.") from exc
        member = self.find_member(cur, org_id, user_id)
        assert member is not None
        return member

    def list_members(self, cur, org_id: str) -> List[OrganizationMember]:
        cur.execute(
            """
            SELECT
                m.organization_id,
                m.user_id,
                m.org_role,
                m.created_at AS joined_at,
                u.nome_completo,
                u.email,
                u.tipo_perfil,
                u.numero_oab
            FROM organization_memberships m
            JOIN users u ON u.id = m.user_id
            WHERE m.organization_id = %s
            ORDER BY m.created_at ASC
            """,
            (org_id,),
        )
        return [_to_member(row) for row in cur.fetchall()]

    def find_member(
        self, cur, org_id: str, user_id: str
    ) -> Optional[OrganizationMember]:
        cur.execute(
            """
            SELECT
                m.organization_id,
                m.user_id,
                m.org_role,
                m.created_at AS joined_at,
                u.nome_completo,
                u.email,
                u.tipo_perfil,
                u.numero_oab
            FROM organization_memberships m
            JOIN users u ON u.id = m.user_id
            WHERE m.organization_id = %s AND m.user_id = %s
            """,
            (org_id, user_id),
        )
        row = cur.fetchone()
        return _to_member(row) if row else None

    def update_member_role(
        self, cur, org_id: str, user_id: str, org_role: str
    ) -> Optional[OrganizationMember]:
        cur.execute(
            """
            UPDATE organization_memberships
            SET org_role = %s
            WHERE organization_id = %s AND user_id = %s
            """,
            (org_role, org_id, user_id),
        )
        if cur.rowcount == 0:
            return None
        return self.find_member(cur, org_id, user_id)

    def remove_member(self, cur, org_id: str, user_id: str) -> bool:
        cur.execute(
            """
            DELETE FROM organization_memberships
            WHERE organization_id = %s AND user_id = %s
            """,
            (org_id, user_id),
        )
        return cur.rowcount > 0

    def count_admins(self, cur, org_id: str) -> int:
        cur.execute(
            """
            SELECT COUNT(*) AS total
            FROM organization_memberships
            WHERE organization_id = %s AND org_role = 'ORG_ADMIN'
            """,
            (org_id,),
        )
        row = cur.fetchone()
        return int(row["total"]) if row else 0

    def find_primary_context_for_user(
        self, cur, user_id: str
    ) -> Optional[UserOrganizationContext]:
        cur.execute(
            """
            SELECT
                o.id AS org_id,
                o.nome AS org_name,
                o.tipo AS org_tipo,
                o.tenancy_mode AS tenant_mode,
                m.org_role AS org_role
            FROM organization_memberships m
            JOIN organizations o ON o.id = m.organization_id
            WHERE m.user_id = %s
            ORDER BY
                CASE WHEN o.tipo <> 'PESSOAL' THEN 0 ELSE 1 END,
                m.created_at DESC
            LIMIT 1
            """,
            (user_id,),
        )
        row = cur.fetchone()
        if not row:
            return None
        return UserOrganizationContext(
            org_id=str(row["org_id"]),
            org_name=row["org_name"],
            org_tipo=row["org_tipo"],
            org_role=row["org_role"],
            tenant_mode=row["tenant_mode"],
        )

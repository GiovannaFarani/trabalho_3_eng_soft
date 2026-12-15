"""Roteador de Conexões Multi-Tenant Híbrido (ADR-017 / NR3).

Consulta o catálogo de organizações no banco primário (Control Plane):
- SHARED_POOL: usa o pool compartilhado e ativa RLS (`SET LOCAL app.current_org_id`).
- DEDICATED_SILO: roteia para o pool PostgreSQL físico dedicado da instituição.
"""
from abc import ABC, abstractmethod
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Dict, Iterator, Optional

from app.db import Database


@dataclass(frozen=True)
class TenantMetadata:
    organization_id: str
    tenancy_mode: str  # 'SHARED_POOL' | 'DEDICATED_SILO'
    db_connection_key: str
    storage_bucket: str
    nome: str = ""


class ITenantConnectionRouter(ABC):
    @abstractmethod
    def resolve_tenant(self, organization_id: str) -> TenantMetadata: ...

    @abstractmethod
    @contextmanager
    def tenant_transaction(self, organization_id: str) -> Iterator: ...

    @abstractmethod
    @contextmanager
    def control_plane_transaction(self) -> Iterator: ...


class HybridTenantConnectionRouter(ITenantConnectionRouter):
    def __init__(
        self,
        shared_db: Database,
        silo_databases: Optional[Dict[str, Database]] = None,
        default_bucket: str = "veridt-evidences",
    ) -> None:
        self._shared_db = shared_db
        self._silo_dbs: Dict[str, Database] = silo_databases or {}
        self._default_bucket = default_bucket

    @contextmanager
    def control_plane_transaction(self):
        with self._shared_db.transaction() as cur:
            yield cur

    def resolve_tenant(self, organization_id: str) -> TenantMetadata:
        with self._shared_db.transaction() as cur:
            cur.execute(
                """
                SELECT id::text AS organization_id,
                       nome,
                       tenancy_mode,
                       db_connection_key,
                       storage_bucket
                FROM organizations
                WHERE id = %s::uuid
                """,
                (organization_id,),
            )
            row = cur.fetchone()

        if not row:
            raise LookupError(f"Organização não encontrada no catálogo: {organization_id}")

        return TenantMetadata(
            organization_id=row["organization_id"],
            nome=row.get("nome", ""),
            tenancy_mode=row["tenancy_mode"],
            db_connection_key=row["db_connection_key"],
            storage_bucket=row["storage_bucket"] or self._default_bucket,
        )

    @contextmanager
    def tenant_transaction(self, organization_id: str):
        meta = self.resolve_tenant(organization_id)

        if meta.tenancy_mode == "DEDICATED_SILO":
            target_db = self._silo_dbs.get(meta.db_connection_key)
            if target_db is None:
                raise RuntimeError(
                    f"Pool dedicado '{meta.db_connection_key}' não configurado para organização {organization_id}."
                )
            with target_db.transaction() as cur:
                yield cur
            return

        # SHARED_POOL: ativa Row-Level Security (RLS) na transação (ADR-017)
        with self._shared_db.transaction() as cur:
            cur.execute("SELECT set_config('app.current_org_id', %s, true)", (organization_id,))
            yield cur
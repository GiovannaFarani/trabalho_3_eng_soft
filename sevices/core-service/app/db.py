from abc import ABC, abstractmethod
from contextlib import contextmanager
from typing import Optional

from psycopg2.extras import RealDictCursor
from psycopg2.pool import ThreadedConnectionPool


class Database:
    def __init__(self, dsn: str, minconn: int = 1, maxconn: int = 10) -> None:
        self._pool = ThreadedConnectionPool(minconn, maxconn, dsn)

    @contextmanager
    def transaction(self, organization_id: Optional[str] = None):
        """Entrega um cursor; ativa RLS se organization_id for informado."""
        conn = self._pool.getconn()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                if organization_id:
                    cur.execute("SET LOCAL app.current_org_id = %s", (organization_id,))
                yield cur
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            self._pool.putconn(conn)

    def close(self) -> None:
        self._pool.closeall()


class ITenantDatabaseRouter(ABC):
    """DIP (SOLID): abstração para roteamento multi-tenant (ADR-017)."""

    @abstractmethod
    def get_database_for_tenant(self, organization_id: str) -> Database: ...


class TenantConnectionRouter(ITenantDatabaseRouter):
    """Resolve dinamicamente o pool (SHARED_POOL vs DEDICATED_SILO)."""

    def __init__(self, primary_db: Database, dedicated_db: Optional[Database] = None) -> None:
        self._primary_db = primary_db
        self._dedicated_db = dedicated_db or primary_db

    def get_database_for_tenant(self, organization_id: str) -> Database:
        with self._primary_db.transaction() as cur:
            cur.execute(
                "SELECT tenancy_mode FROM organizations WHERE id = %s",
                (organization_id,),
            )
            row = cur.fetchone()

        if row and row["tenancy_mode"] == "DEDICATED_SILO":
            return self._dedicated_db
        return self._primary_db

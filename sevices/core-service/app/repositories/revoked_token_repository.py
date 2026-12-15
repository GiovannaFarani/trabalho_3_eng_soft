"""Escrita na blacklist de tokens (REQ 04 - Logout e NR1 - Mudança de papel, ADR-005).

A LEITURA da blacklist (`is_revoked` e `is_revoked_for_user_org`) fica em
app/security/token_blacklist.py. A ESCRITA só acontece no core-service
(logout e rebaixamento/remoção de membros), mantendo ISP.

Para revogação por (user_id, org_id) sem alterar o schema de `revoked_tokens`,
gravamos um marcador determinístico `revoked_before:{user_id}:{org_id}` com o
timestamp `revoked_before` na coluna `expires_at`.
"""
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Optional

USER_ORG_REVOCATION_PREFIX = "revoked_before"


def user_org_revocation_key(user_id: str, org_id: str) -> str:
    return f"{USER_ORG_REVOCATION_PREFIX}:{user_id}:{org_id}"


class IRevokedTokenRepository(ABC):
    @abstractmethod
    def revoke(self, cur, token: str, expires_at: datetime) -> None:
        """Coloca o token na blacklist até `expires_at` (idempotente)."""

    @abstractmethod
    def revoke_user_org(
        self, cur, user_id: str, org_id: str, revoked_before: datetime
    ) -> None:
        """Invalida imediatamente todos os tokens de (user_id, org_id) emitidos até `revoked_before`."""

    @abstractmethod
    def get_revoked_before(
        self, cur, user_id: str, org_id: str
    ) -> Optional[datetime]:
        """Retorna o timestamp `revoked_before` de (user_id, org_id), se houver."""


class PgRevokedTokenRepository(IRevokedTokenRepository):
    def revoke(self, cur, token: str, expires_at: datetime) -> None:
        cur.execute(
            "INSERT INTO revoked_tokens (token, expires_at) VALUES (%s, %s) "
            "ON CONFLICT (token) DO NOTHING",
            (token, expires_at),
        )

    def revoke_user_org(
        self, cur, user_id: str, org_id: str, revoked_before: datetime
    ) -> None:
        key = user_org_revocation_key(user_id, org_id)
        cur.execute(
            "INSERT INTO revoked_tokens (token, expires_at) VALUES (%s, %s) "
            "ON CONFLICT (token) DO UPDATE SET expires_at = GREATEST(revoked_tokens.expires_at, EXCLUDED.expires_at)",
            (key, revoked_before),
        )

    def get_revoked_before(
        self, cur, user_id: str, org_id: str
    ) -> Optional[datetime]:
        key = user_org_revocation_key(user_id, org_id)
        cur.execute("SELECT expires_at FROM revoked_tokens WHERE token = %s", (key,))
        row = cur.fetchone()
        return row["expires_at"] if row else None

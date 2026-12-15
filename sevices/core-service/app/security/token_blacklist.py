"""Blacklist de tokens revogados (ADR-005, logout do REQ 04 e mudança de papel NR1).

A Pessoa 1 INSERE tokens em `revoked_tokens` no logout e marcadores
`revoked_before:{user_id}:{org_id}` ao alterar/remover papel; aqui só CONSULTAMOS.
A abstração ITokenBlacklist permite testar a autenticação sem banco (DIP).
"""
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Optional

from app.db import Database


class ITokenBlacklist(ABC):
    @abstractmethod
    def is_revoked(self, token: str) -> bool:
        """True se o token foi revogado (logout)."""

    def is_revoked_for_user_org(
        self,
        user_id: str,
        org_id: str,
        issued_at: Optional[datetime],
    ) -> bool:
        """True se tokens de (user_id, org_id) emitidos até revoked_before foram invalidados."""
        return False


class PostgresTokenBlacklist(ITokenBlacklist):
    def __init__(self, database: Database) -> None:
        self._db = database

    def is_revoked(self, token: str) -> bool:
        with self._db.transaction() as cur:
            cur.execute("SELECT 1 FROM revoked_tokens WHERE token = %s", (token,))
            return cur.fetchone() is not None

    def is_revoked_for_user_org(
        self,
        user_id: str,
        org_id: str,
        issued_at: Optional[datetime],
    ) -> bool:
        key = f"revoked_before:{user_id}:{org_id}"
        with self._db.transaction() as cur:
            cur.execute("SELECT expires_at FROM revoked_tokens WHERE token = %s", (key,))
            row = cur.fetchone()
            if not row:
                return False
            if issued_at is None:
                return True
            return issued_at <= row["expires_at"]

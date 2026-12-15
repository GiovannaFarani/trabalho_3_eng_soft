"""Emissão de JWT no login (REQ 03 - ADR-005 / ADR-018).

Os claims seguem o contrato esperado pelo TokenVerifier (app/security/auth.py):
sub, nome, email, role (perfil profissional), oab, org_id, org_name, org_role
(papel organizacional), tenant_mode, credit_balance, iat e exp.
"""
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Optional

import jwt


class ITokenIssuer(ABC):
    @abstractmethod
    def issue(
        self,
        user_id: str,
        nome: str,
        email: str,
        role: str,
        oab: Optional[str],
        *,
        org_id: Optional[str] = None,
        org_name: Optional[str] = None,
        org_role: str = "ORG_ADMIN",
        tenant_mode: str = "SHARED_POOL",
        credit_balance: Optional[int] = None,
    ) -> str: ...

    @abstractmethod
    def expiration_of(self, token: str) -> datetime:
        """Data de expiração (UTC, sem fuso) de um token já validado."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class JwtTokenIssuer(ITokenIssuer):
    def __init__(
        self,
        secret: str,
        algorithm: str,
        expires_in_minutes: int = 60,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._secret = secret
        self._algorithm = algorithm
        self._ttl = timedelta(minutes=expires_in_minutes)
        self._clock = clock

    def issue(
        self,
        user_id: str,
        nome: str,
        email: str,
        role: str,
        oab: Optional[str],
        *,
        org_id: Optional[str] = None,
        org_name: Optional[str] = None,
        org_role: str = "ORG_ADMIN",
        tenant_mode: str = "SHARED_POOL",
        credit_balance: Optional[int] = None,
    ) -> str:
        now = self._clock()
        claims: Dict[str, Any] = {
            "sub": user_id,
            "nome": nome,
            "email": email,
            "role": role,
            "oab": oab,
            "org_id": org_id,
            "org_role": org_role,
            "tenant_mode": tenant_mode,
            "iat": int(now.timestamp()),
            "exp": int((now + self._ttl).timestamp()),
        }
        if org_name is not None:
            claims["org_name"] = org_name
        if credit_balance is not None:
            claims["credit_balance"] = credit_balance
        return jwt.encode(claims, self._secret, algorithm=self._algorithm)

    def expiration_of(self, token: str) -> datetime:
        # O token já passou pelo TokenVerifier; aqui só lemos o `exp`.
        claims = jwt.decode(
            token,
            self._secret,
            algorithms=[self._algorithm],
            options={"require": ["exp"], "verify_exp": False},
        )
        # A coluna revoked_tokens.expires_at é TIMESTAMP sem fuso: guardamos em UTC.
        return datetime.fromtimestamp(claims["exp"], tz=timezone.utc).replace(tzinfo=None)

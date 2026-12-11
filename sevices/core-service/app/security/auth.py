"""Autenticação JWT + Blacklist + RBAC (ADR-005, ADR-010 e ADR-018)."""
from dataclasses import dataclass
from typing import Callable, Optional

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.security.token_blacklist import ITokenBlacklist

_bearer = HTTPBearer(auto_error=False)
_UNAUTHENTICATED = {"WWW-Authenticate": "Bearer"}


@dataclass(frozen=True)
class AuthenticatedUser:
    id: str
    nome: Optional[str]
    email: Optional[str]
    role: str
    oab: Optional[str]
    org_id: Optional[str] = None
    org_role: str = "VIEWER"


class AuthenticationError(Exception):
    """Token ausente, inválido, expirado ou revogado."""


class TokenVerifier:
    """Valida um JWT (regra de negócio), sem saber nada de HTTP."""

    def __init__(self, secret: str, algorithm: str, blacklist: ITokenBlacklist) -> None:
        self._secret = secret
        self._algorithm = algorithm
        self._blacklist = blacklist

    def verify(self, token: str) -> AuthenticatedUser:
        try:
            claims = jwt.decode(
                token,
                self._secret,
                algorithms=[self._algorithm],
                options={"require": ["exp", "sub"]},
            )
        except jwt.ExpiredSignatureError as exc:
            raise AuthenticationError("Token expirado. Faça login novamente.") from exc
        except jwt.InvalidTokenError as exc:
            raise AuthenticationError("Token inválido.") from exc

        if self._blacklist.is_revoked(token):
            raise AuthenticationError("Sessão encerrada. Faça login novamente")

        role = claims.get("role")
        if not role:
            raise AuthenticationError("Token inválido.")
        return AuthenticatedUser(
            id=str(claims["sub"]),
            nome=claims.get("nome"),
            email=claims.get("email"),
            role=role,
            oab=claims.get("oab"),
            org_id=claims.get("org_id"),
            org_role=claims.get("org_role", "VIEWER"),
        )


def get_token_verifier() -> TokenVerifier:  # pragma: no cover - sobrescrita por app.dependencies
    raise NotImplementedError("Registre o provider em app.dependencies")


def get_current_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    verifier: TokenVerifier = Depends(get_token_verifier),
) -> AuthenticatedUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Autenticação necessária.",
            headers=_UNAUTHENTICATED,
        )
    try:
        user = verifier.verify(credentials.credentials)
    except AuthenticationError as exc:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, str(exc), headers=_UNAUTHENTICATED
        ) from exc

    request.state.actor_user_id = user.id
    request.state.organization_id = user.org_id
    request.state.actor_role = user.org_role
    return user


def require_roles(*allowed_roles: str) -> Callable[..., AuthenticatedUser]:
    """RBAC profissional: permite apenas os papéis informados ('ADVOGADO', 'USUARIO_COMUM')."""

    def dependency(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        if user.role not in allowed_roles:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, "Você não tem permissão para acessar este recurso."
            )
        return user

    return dependency


def require_org_roles(*allowed_org_roles: str) -> Callable[..., AuthenticatedUser]:
    """RBAC organizacional (ADR-018): 'ORG_ADMIN', 'RECORDER', 'VIEWER'."""

    def dependency(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        if user.org_role not in allowed_org_roles:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"Papel organizacional '{user.org_role}' sem permissão para esta ação.",
            )
        return user

    return dependency

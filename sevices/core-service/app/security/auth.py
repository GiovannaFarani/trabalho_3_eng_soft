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
    org_id: Optional[str]
    org_role: str
    token: str


class TokenVerifier:
    def __init__(self, secret: str, algorithm: str, blacklist: ITokenBlacklist) -> None:
        self._secret = secret
        self._algorithm = algorithm
        self._blacklist = blacklist

    def verify(self, token: str) -> AuthenticatedUser:
        try:
            payload = jwt.decode(token, self._secret, algorithms=[self._algorithm])
        except jwt.ExpiredSignatureError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token expirado. Faça login novamente.",
                headers=_UNAUTHENTICATED,
            )
        except jwt.InvalidTokenError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token inválido.",
                headers=_UNAUTHENTICATED,
            )

        if self._blacklist.is_revoked(token):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Sessão encerrada. Faça login novamente.",
                headers=_UNAUTHENTICATED,
            )

        return AuthenticatedUser(
            id=str(payload["sub"]),
            nome=payload.get("nome"),
            email=payload.get("email"),
            role=payload.get("role", "USUARIO_COMUM"),
            oab=payload.get("oab"),
            org_id=payload.get("org_id"),
            org_role=payload.get("org_role", "VIEWER"),
            token=token,
        )


_verifier_provider: Optional[Callable[[], TokenVerifier]] = None


def configure_token_verifier(provider: Callable[[], TokenVerifier]) -> None:
    global _verifier_provider
    _verifier_provider = provider


def get_current_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
) -> AuthenticatedUser:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Credenciais de autenticação não fornecidas.",
            headers=_UNAUTHENTICATED,
        )
    if _verifier_provider is None:
        raise RuntimeError("TokenVerifier não configurado.")

    user = _verifier_provider().verify(credentials.credentials)
    # Disponibiliza contexto organizacional para o middleware de log (ADR-009)
    request.state.actor_user_id = user.id
    request.state.organization_id = user.org_id
    request.state.actor_role = user.org_role
    return user


def require_roles(*allowed_roles: str) -> Callable:
    """RBAC de perfil profissional (ADVOGADO / USUARIO_COMUM)."""
    def _checker(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        if user.role not in allowed_roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Acesso negado.")
        return user
    return _checker


def require_org_roles(*allowed_org_roles: str) -> Callable:
    """RBAC organizacional (ORG_ADMIN / RECORDER / VIEWER - ADR-018)."""
    def _checker(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        if user.org_role not in allowed_org_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Papel organizacional '{user.org_role}' sem permissão para esta ação.",
            )
        return user
    return _checker

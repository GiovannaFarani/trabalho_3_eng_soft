"""AuthService - regras de negócio de Cadastro, Login e Logout (REQ 01, 03, 04).

SRP (Single Responsibility Principle) - ponto a mostrar ao professor
(Pessoa 1). O fluxo de autenticação foi dividido em 3 camadas, cada uma com
UM motivo para mudar:

  - AuthController  (app/routers/auth_router.py)
        só HTTP: lê o corpo, chama o service, converte erro em status code;
  - AuthService     (este arquivo)
        só REGRAS: termos LGPD, senha forte, Decisão D1 (OAB), credenciais,
        emissão/revogação do JWT;
  - UserRepository  (app/repositories/user_repository.py)
        só SQL na tabela `users`.

Se a regra da OAB mudar, só este arquivo muda. Se trocarmos o PostgreSQL, só o
repository muda. Se a API mudar de rota/status, só o controller muda.

Este módulo não importa FastAPI, psycopg2 nem bcrypt (verificado em
tests/test_architecture.py): tudo chega pelo construtor.
"""
import logging
import re
from dataclasses import dataclass, replace
from typing import Callable, ContextManager, Optional

from app.domain.errors import (
    CpfAlreadyRegisteredError,
    EmailAlreadyRegisteredError,
    InvalidCpfError,
    InvalidCredentialsError,
    MissingOabError,
    TermsNotAcceptedError,
    WeakPasswordError,
)
from app.domain.password_policy import PASSWORD_RULE_MESSAGE, is_strong_password
from app.logging_config import log_event
from app.repositories.organization_repository import IOrganizationRepository
from app.repositories.revoked_token_repository import IRevokedTokenRepository
from app.repositories.user_repository import IUserRepository, NewUser, User
from app.repositories.wallet_repository import IWalletRepository
from app.security.jwt_issuer import ITokenIssuer
from app.security.password_hasher import IPasswordHasher

ADVOGADO = "ADVOGADO"
USUARIO_COMUM = "USUARIO_COMUM"
PERFIS = (ADVOGADO, USUARIO_COMUM)

TERMS_MESSAGE = "É obrigatório aceitar os Termos de Uso e Política de Privacidade"
OAB_MESSAGE = "O número da OAB é obrigatório para o perfil Advogado."
CPF_MESSAGE = "CPF inválido: informe os 11 dígitos."
CREDENTIALS_MESSAGE = "E-mail ou senha inválidos."

# Hash bcrypt válido de uma senha qualquer: usado quando o e-mail não existe,
# para o login levar o mesmo tempo nos dois casos e não revelar quais e-mails
# estão cadastrados (enumeração de usuários por tempo de resposta).
_DUMMY_HASH = "$2b$12$ppgGXFOhS0vFvFUODRkezellDurYk9s89SXUugSxFQQSNv8wZU62e"


@dataclass(frozen=True)
class RegisterCommand:
    nome_completo: str
    email: str
    senha: str
    cpf: str
    tipo_perfil: str
    numero_oab: Optional[str]
    termos_aceitos: bool


@dataclass(frozen=True)
class LoginResult:
    token: str
    user: User


def _normalize_cpf(cpf: str) -> str:
    digits = re.sub(r"\D", "", cpf or "")
    if len(digits) != 11:
        raise InvalidCpfError(CPF_MESSAGE)
    return f"{digits[:3]}.{digits[3:6]}.{digits[6:9]}-{digits[9:]}"


class AuthService:
    def __init__(
        self,
        users: IUserRepository,
        revoked_tokens: IRevokedTokenRepository,
        hasher: IPasswordHasher,
        tokens: ITokenIssuer,
        transaction: Callable[[], ContextManager],
        organizations: Optional[IOrganizationRepository] = None,
        wallets: Optional[IWalletRepository] = None,
        tenant_transaction: Optional[Callable[[str], ContextManager]] = None,
    ) -> None:
        self._users = users
        self._revoked = revoked_tokens
        self._hasher = hasher
        self._tokens = tokens
        self._transaction = transaction
        self._organizations = organizations
        self._wallets = wallets
        self._tenant_transaction = tenant_transaction

    # ------------------------------------------------------------ REQ 01 + ADR-018
    def register(self, cmd: RegisterCommand) -> User:
        # Validação 1 - Termos LGPD
        if cmd.termos_aceitos is not True:
            raise TermsNotAcceptedError(TERMS_MESSAGE)
        # Validação 2 - Senha forte (mesma regra da Tela 1 e do REQ 02)
        if not is_strong_password(cmd.senha):
            raise WeakPasswordError(PASSWORD_RULE_MESSAGE)
        # Validação 3 - Decisão D1: OAB obrigatória só para Advogado
        if cmd.tipo_perfil not in PERFIS:
            raise ValueError(f"tipo_perfil deve ser um de {PERFIS}")
        oab = (cmd.numero_oab or "").strip()
        if cmd.tipo_perfil == ADVOGADO and not oab:
            raise MissingOabError(OAB_MESSAGE)
        numero_oab = oab if cmd.tipo_perfil == ADVOGADO else None  # Usuário Comum: força NULL

        new_user = NewUser(
            nome_completo=cmd.nome_completo.strip(),
            email=cmd.email.strip().lower(),
            senha_hash=self._hasher.hash(cmd.senha),
            cpf=_normalize_cpf(cmd.cpf),
            tipo_perfil=cmd.tipo_perfil,
            numero_oab=numero_oab,
            termos_aceitos=True,
        )
        try:
            with self._transaction() as cur:
                user = self._users.create(cur, new_user)
                # ADR-018: cria atomicamente Organização Pessoal + vínculo ORG_ADMIN + carteira com saldo 0
                if self._organizations is not None:
                    org = self._organizations.create_organization(
                        cur,
                        nome=f"Organização Pessoal — {user.nome_completo}",
                        tipo="PESSOAL",
                        tenancy_mode="SHARED_POOL",
                        db_connection_key="PRIMARY",
                        storage_bucket="veridt-evidences",
                    )
                    self._organizations.add_member(cur, org.id, user.id, "ORG_ADMIN")
                    if self._wallets is not None:
                        self._wallets.create_wallet(cur, org.id, initial_balance=0)
                    user = replace(
                        user,
                        org_id=org.id,
                        org_name=org.nome,
                        org_role="ORG_ADMIN",
                        tenant_mode=org.tenancy_mode,
                        credit_balance=0,
                    )
        except EmailAlreadyRegisteredError:
            log_event(logging.INFO, "user_register_duplicate_email")
            raise
        except CpfAlreadyRegisteredError:
            log_event(logging.INFO, "user_register_duplicate_cpf")
            raise
        log_event(
            logging.INFO,
            "user_registered",
            userId=user.id,
            role=user.tipo_perfil,
            organization_id=user.org_id,
        )
        return user

    # ------------------------------------------------------------ REQ 03 + ADR-005/018
    def login(self, email: str, senha: str) -> LoginResult:
        org_ctx = None
        credit_balance: Optional[int] = None

        with self._transaction() as cur:
            user = self._users.find_by_email(cur, email.strip())
            if user is not None and self._organizations is not None:
                org_ctx = self._organizations.find_primary_context_for_user(cur, user.id)
                if org_ctx is not None and self._wallets is not None and self._tenant_transaction is None:
                    wallet = self._wallets.get_wallet(cur, org_ctx.org_id)
                    credit_balance = wallet.saldo if wallet else 0

        password_ok = self._hasher.verify(senha, user.senha_hash if user else _DUMMY_HASH)
        if user is None or not password_ok:
            log_event(logging.INFO, "user_login_failed")
            raise InvalidCredentialsError(CREDENTIALS_MESSAGE)

        if org_ctx is not None and self._wallets is not None and self._tenant_transaction is not None:
            with self._tenant_transaction(org_ctx.org_id) as tcur:
                wallet = self._wallets.get_wallet(tcur, org_ctx.org_id)
                credit_balance = wallet.saldo if wallet else 0

        org_id = org_ctx.org_id if org_ctx else user.org_id
        org_name = org_ctx.org_name if org_ctx else user.org_name
        org_role = org_ctx.org_role if org_ctx else (user.org_role or "ORG_ADMIN")
        tenant_mode = org_ctx.tenant_mode if org_ctx else (user.tenant_mode or "SHARED_POOL")

        enriched_user = replace(
            user,
            org_id=org_id,
            org_name=org_name,
            org_role=org_role,
            tenant_mode=tenant_mode,
            credit_balance=credit_balance,
        )

        token = self._tokens.issue(
            user_id=enriched_user.id,
            nome=enriched_user.nome_completo,
            email=enriched_user.email,
            role=enriched_user.tipo_perfil,
            oab=enriched_user.numero_oab,
            org_id=org_id,
            org_name=org_name,
            org_role=org_role,
            tenant_mode=tenant_mode,
            credit_balance=credit_balance,
        )
        log_event(
            logging.INFO,
            "user_logged_in",
            userId=enriched_user.id,
            role=enriched_user.tipo_perfil,
            organization_id=org_id,
            actor_role=org_role,
        )
        return LoginResult(token=token, user=enriched_user)

    # ------------------------------------------------------------ REQ 04
    def logout(self, token: str, user_id: str) -> None:
        """Revoga o token (já validado pelo TokenVerifier) até ele expirar."""
        expires_at = self._tokens.expiration_of(token)
        with self._transaction() as cur:
            self._revoked.revoke(cur, token, expires_at)
        log_event(logging.INFO, "user_logged_out", userId=user_id)

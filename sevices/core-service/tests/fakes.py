"""Dublês de teste (fakes) em memória para as abstrações do projeto."""
from contextlib import contextmanager
from typing import Any, Dict, List, Optional

from app.domain.errors import MessagePublishError
from app.messaging.publisher import IMessagePublisher
from app.repositories.password_reset_repository import IPasswordResetRepository
from app.repositories.user_account_gateway import IUserAccountGateway, UserAccount
from app.security.token_blacklist import ITokenBlacklist


class FakePublisher(IMessagePublisher):
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.messages: List[Dict[str, Any]] = []

    def publish(self, queue, payload, correlation_id=None):
        if self.fail:
            raise MessagePublishError("broker fora do ar")
        self.messages.append({"queue": queue, "payload": payload, "correlation_id": correlation_id})


class FakeUsers(IUserAccountGateway):
    def __init__(self) -> None:
        self.by_email = {"fulano@exemplo.com.br": UserAccount("u-1", "Dr. Fulano da Silva", "fulano@exemplo.com.br")}
        self.password_hashes: Dict[str, str] = {}

    def find_by_email(self, cur, email) -> Optional[UserAccount]:
        return self.by_email.get(email.lower())

    def update_password_hash(self, cur, user_id, password_hash) -> None:
        self.password_hashes[user_id] = password_hash


class FakeResets(IPasswordResetRepository):
    def __init__(self) -> None:
        self.rows: List[Dict[str, Any]] = []

    def invalidate_pending(self, cur, user_id) -> None:
        for r in self.rows:
            if r["user_id"] == user_id:
                r["used"] = True

    def create(self, cur, user_id, token_hash, expires_at) -> None:
        self.rows.append({"user_id": user_id, "token_hash": token_hash, "expires_at": expires_at, "used": False})

    def consume_valid(self, cur, token_hash, now):
        for r in self.rows:
            if r["token_hash"] == token_hash and not r["used"] and r["expires_at"] > now:
                r["used"] = True
                return r["user_id"]
        return None


@contextmanager
def fake_transaction():
    yield None


class FakeBlacklist(ITokenBlacklist):
    def __init__(self, revoked=()) -> None:
        self.revoked = set(revoked)
        self.revoked_before: Dict[tuple, Any] = {}

    def is_revoked(self, token: str) -> bool:
        return token in self.revoked

    def is_revoked_for_user_org(self, user_id: str, org_id: str, issued_at) -> bool:
        cutoff = self.revoked_before.get((user_id, org_id))
        if cutoff is None:
            return False
        if issued_at is None:
            return True
        return issued_at <= cutoff


# ------------------------------------------------- Cadastro / Login / Logout
from datetime import datetime, timezone  # noqa: E402
from decimal import Decimal  # noqa: E402
import threading  # noqa: E402
import uuid  # noqa: E402

from app.domain.errors import (  # noqa: E402
    CpfAlreadyRegisteredError,
    EmailAlreadyRegisteredError,
    MemberAlreadyExistsError,
)
from app.repositories.billing_repository import (  # noqa: E402
    CreditPackage,
    IBillingRepository,
    NewPaymentOrder,
    PaymentOrderRecord,
)
from app.repositories.organization_repository import (  # noqa: E402
    IOrganizationRepository,
    Organization,
    OrganizationMember,
    UserOrganizationContext,
)
from app.repositories.revoked_token_repository import IRevokedTokenRepository  # noqa: E402
from app.repositories.user_repository import IUserRepository, NewUser, User  # noqa: E402
from app.repositories.wallet_repository import (  # noqa: E402
    CreditLedgerRow,
    IWalletRepository,
    Wallet,
)
from app.security.password_hasher import IPasswordHasher  # noqa: E402


class FakeHasher(IPasswordHasher):
    def hash(self, password):
        return "h:" + password

    def verify(self, password, password_hash):
        return password_hash == "h:" + password


class FakeUserRepository(IUserRepository):
    def __init__(self) -> None:
        self.users: Dict[str, User] = {}

    def find_by_email(self, cur, email):
        return self.users.get(email.lower())

    def find_by_cpf(self, cur, cpf):
        for existing in self.users.values():
            if existing.cpf == cpf:
                return existing
        return None

    def find_by_id(self, cur, user_id: str) -> Optional[User]:
        for existing in self.users.values():
            if existing.id == user_id:
                return existing
        return None

    def find_many_by_ids(self, cur, user_ids: List[str]) -> Dict[str, User]:
        wanted = set(user_ids)
        return {u.id: u for u in self.users.values() if u.id in wanted}

    def create(self, cur, user: NewUser) -> User:
        if user.email.lower() in self.users:
            raise EmailAlreadyRegisteredError("E-mail já cadastrado.")
        if self.find_by_cpf(cur, user.cpf) is not None:
            raise CpfAlreadyRegisteredError("CPF já cadastrado.")
        created = User(
            id=str(uuid.uuid4()), nome_completo=user.nome_completo, email=user.email,
            senha_hash=user.senha_hash, cpf=user.cpf, tipo_perfil=user.tipo_perfil,
            numero_oab=user.numero_oab,
        )
        self.users[user.email.lower()] = created
        return created


class FakeRevokedTokens(IRevokedTokenRepository):
    """Escreve no mesmo conjunto que a FakeBlacklist lê: simula a tabela revoked_tokens."""

    def __init__(self, blacklist: FakeBlacklist) -> None:
        self.blacklist = blacklist
        self.expirations: Dict[str, Any] = {}

    def revoke(self, cur, token, expires_at):
        self.blacklist.revoked.add(token)
        self.expirations[token] = expires_at

    def revoke_user_org(self, cur, user_id, org_id, revoked_before):
        key = (user_id, org_id)
        existing = self.blacklist.revoked_before.get(key)
        if existing is None or revoked_before > existing:
            self.blacklist.revoked_before[key] = revoked_before

    def get_revoked_before(self, cur, user_id, org_id):
        return self.blacklist.revoked_before.get((user_id, org_id))


class FakeOrganizationRepository(IOrganizationRepository):
    def __init__(self, users: FakeUserRepository) -> None:
        self._users = users
        self.organizations: Dict[str, Organization] = {}
        self.memberships: List[Dict[str, Any]] = []

    def create_organization(
        self,
        cur,
        nome: str,
        tipo: str,
        tenancy_mode: str,
        db_connection_key: str = "PRIMARY",
        storage_bucket: str = "veridt-evidences",
    ) -> Organization:
        org = Organization(
            id=str(uuid.uuid4()),
            nome=nome,
            tipo=tipo,
            tenancy_mode=tenancy_mode,
            db_connection_key=db_connection_key,
            storage_bucket=storage_bucket,
            created_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
        self.organizations[org.id] = org
        return org

    def find_by_id(self, cur, org_id: str) -> Optional[Organization]:
        return self.organizations.get(org_id)

    def _hydrate_member(self, row: Dict[str, Any]) -> OrganizationMember:
        user = self._users.find_by_id(None, row["user_id"])
        assert user is not None
        return OrganizationMember(
            user_id=user.id,
            organization_id=row["organization_id"],
            nome_completo=user.nome_completo,
            email=user.email,
            tipo_perfil=user.tipo_perfil,
            numero_oab=user.numero_oab,
            org_role=row["org_role"],
            joined_at=row["created_at"],
        )

    def add_member(self, cur, org_id: str, user_id: str, org_role: str) -> OrganizationMember:
        for row in self.memberships:
            if row["organization_id"] == org_id and row["user_id"] == user_id:
                raise MemberAlreadyExistsError("Usuário já é membro desta organização.")
        entry = {
            "organization_id": org_id,
            "user_id": user_id,
            "org_role": org_role,
            "created_at": datetime.now(timezone.utc).replace(tzinfo=None),
        }
        self.memberships.append(entry)
        return self._hydrate_member(entry)

    def list_members(self, cur, org_id: str) -> List[OrganizationMember]:
        return [
            self._hydrate_member(r)
            for r in self.memberships
            if r["organization_id"] == org_id
        ]

    def find_member(self, cur, org_id: str, user_id: str) -> Optional[OrganizationMember]:
        for r in self.memberships:
            if r["organization_id"] == org_id and r["user_id"] == user_id:
                return self._hydrate_member(r)
        return None

    def update_member_role(
        self, cur, org_id: str, user_id: str, org_role: str
    ) -> Optional[OrganizationMember]:
        for r in self.memberships:
            if r["organization_id"] == org_id and r["user_id"] == user_id:
                r["org_role"] = org_role
                return self._hydrate_member(r)
        return None

    def remove_member(self, cur, org_id: str, user_id: str) -> bool:
        for idx, r in enumerate(self.memberships):
            if r["organization_id"] == org_id and r["user_id"] == user_id:
                self.memberships.pop(idx)
                return True
        return False

    def count_admins(self, cur, org_id: str) -> int:
        return sum(
            1
            for r in self.memberships
            if r["organization_id"] == org_id and r["org_role"] == "ORG_ADMIN"
        )

    def find_primary_context_for_user(
        self, cur, user_id: str
    ) -> Optional[UserOrganizationContext]:
        matches = [r for r in self.memberships if r["user_id"] == user_id]
        if not matches:
            return None
        matches.sort(
            key=lambda r: (
                0 if self.organizations[r["organization_id"]].tipo != "PESSOAL" else 1,
                -r["created_at"].timestamp(),
            )
        )
        chosen = matches[0]
        org = self.organizations[chosen["organization_id"]]
        return UserOrganizationContext(
            org_id=org.id,
            org_name=org.nome,
            org_tipo=org.tipo,
            org_role=chosen["org_role"],
            tenant_mode=org.tenancy_mode,
        )


class FakeWalletRepository(IWalletRepository):
    def __init__(self) -> None:
        self.wallets: Dict[str, int] = {}
        self.ledger: List[CreditLedgerRow] = []
        self.for_update_calls: int = 0
        self._lock = threading.Lock()

    @contextmanager
    def locked_tenant_transaction(self, org_id: str):
        """Simula a transação serializada pelo SELECT ... FOR UPDATE no Postgres."""
        with self._lock:
            yield None

    def create_wallet(self, cur, org_id: str, initial_balance: int = 0) -> Wallet:
        self.wallets.setdefault(org_id, initial_balance)
        return Wallet(
            organization_id=org_id,
            saldo=self.wallets[org_id],
            updated_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )

    def get_wallet(self, cur, org_id: str) -> Optional[Wallet]:
        if org_id not in self.wallets:
            return None
        return Wallet(
            organization_id=org_id,
            saldo=self.wallets[org_id],
            updated_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )

    def get_balance_for_update(self, cur, org_id: str) -> Optional[int]:
        self.for_update_calls += 1
        return self.wallets.get(org_id)

    def update_balance(self, cur, org_id: str, delta: int) -> int:
        self.wallets[org_id] = self.wallets[org_id] + delta
        return self.wallets[org_id]

    def append_ledger(
        self, cur, org_id: str, actor_user_id: str, delta: int, tipo: str, reference_id: Optional[str]
    ) -> CreditLedgerRow:
        row = CreditLedgerRow(
            id=str(uuid.uuid4()),
            organization_id=org_id,
            actor_user_id=actor_user_id,
            delta=delta,
            tipo=tipo,
            reference_id=reference_id,
            created_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
        self.ledger.append(row)
        return row

    def has_ledger_entry(self, cur, org_id: str, tipo: str, reference_id: str) -> bool:
        return any(
            r.organization_id == org_id and r.tipo == tipo and r.reference_id == reference_id
            for r in self.ledger
        )

    def list_ledger(self, cur, org_id: str) -> List[CreditLedgerRow]:
        return [r for r in reversed(self.ledger) if r.organization_id == org_id]


DEFAULT_CREDIT_PACKAGES = [
    CreditPackage(
        id="BASICO",
        nome="Pacote Básico",
        quantidade_creditos=5,
        valor_unitario=Decimal("19.90"),
        valor_total=Decimal("99.50"),
        descricao_beneficios="Para registros pontuais e primeiras capturas.",
    ),
    CreditPackage(
        id="MEDIO",
        nome="Pacote Médio",
        quantidade_creditos=15,
        valor_unitario=Decimal("16.90"),
        valor_total=Decimal("253.50"),
        descricao_beneficios="Mais flexibilidade para sua rotina de casos.",
    ),
    CreditPackage(
        id="PREMIUM",
        nome="Pacote Premium",
        quantidade_creditos=50,
        valor_unitario=Decimal("13.90"),
        valor_total=Decimal("695.00"),
        descricao_beneficios="Volume para equipes e demandas recorrentes.",
    ),
]


class FakeBillingRepository(IBillingRepository):
    def __init__(self, packages: Optional[List[CreditPackage]] = None) -> None:
        self.packages: List[CreditPackage] = list(packages or DEFAULT_CREDIT_PACKAGES)
        self.orders: Dict[str, PaymentOrderRecord] = {}

    def list_packages(self, cur) -> List[CreditPackage]:
        return list(self.packages)

    def find_package_by_id(self, cur, package_id: str) -> Optional[CreditPackage]:
        target = package_id.upper()
        for pkg in self.packages:
            if pkg.id.upper() == target:
                return pkg
        return None

    def create_order(self, cur, order: NewPaymentOrder) -> PaymentOrderRecord:
        created = PaymentOrderRecord(
            id=str(uuid.uuid4()),
            organization_id=order.organization_id,
            actor_user_id=order.actor_user_id,
            package_id=order.package_id,
            valor_total=order.valor_total,
            metodo_pagamento=order.metodo_pagamento,
            status=order.status,
            idempotency_key=order.idempotency_key,
            nome_completo=order.nome_completo,
            email=order.email,
            telefone=order.telefone,
            cpf_cnpj=order.cpf_cnpj,
            cep=order.cep,
            endereco=order.endereco,
            numero=order.numero,
            complemento=order.complemento,
            bairro=order.bairro,
            cidade=order.cidade,
            estado=order.estado,
            pix_qr_code=order.pix_qr_code,
            pix_copia_cola=order.pix_copia_cola,
            created_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
        self.orders[created.id] = created
        return created

    def find_order_by_id(
        self, cur, order_id: str, org_id: Optional[str] = None
    ) -> Optional[PaymentOrderRecord]:
        found = self.orders.get(order_id)
        if found is None:
            return None
        if org_id and found.organization_id != org_id:
            return None
        return found

    def find_order_by_idempotency_key(
        self, cur, idempotency_key: str
    ) -> Optional[PaymentOrderRecord]:
        for order in self.orders.values():
            if order.idempotency_key == idempotency_key:
                return order
        return None

    def lock_order_for_update(self, cur, order_id: str) -> Optional[PaymentOrderRecord]:
        return self.orders.get(order_id)

    def mark_order_paid(self, cur, order_id: str) -> PaymentOrderRecord:
        existing = self.orders[order_id]
        updated = PaymentOrderRecord(
            **{**existing.__dict__, "status": "PAGO"}
        )
        self.orders[order_id] = updated
        return updated

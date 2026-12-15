"""WalletService (NR2, ADR-003, ADR-012, ADR-018) - camada de REGRAS DE NEGÓCIO (SRP).

Responsabilidade ÚNICA: operações transacionais ACID sobre a carteira compartilhada
da organização (`credit_wallets`) e registro imutável no livro-razão (`credit_ledger`):
  - reserve_credit(org_id, actor_user_id, record_id)
  - refund_credit(org_id, actor_user_id, record_id, reason)
  - credit_organization(...) (compras confirmadas e alocações contratuais)
  - get_balance / list_ledger (compatível com SHARED_POOL + RLS e DEDICATED_SILO)

Usa lock pessimista no PostgreSQL (`SELECT saldo ... FOR UPDATE`) via IWalletRepository
para eliminar race conditions em capturas concorrentes da mesma organização.
"""
from dataclasses import dataclass
from datetime import datetime
import logging
from typing import Callable, ContextManager, List, Optional

from app.domain.errors import (
    InsufficientCreditsError,
    InvalidCreditAmountError,
    WalletNotFoundError,
)
from app.logging_config import log_event
from app.repositories.user_repository import IUserRepository
from app.repositories.wallet_repository import IWalletRepository

_LEDGER_OPERATION_MAP = {
    "COMPRA": "PURCHASE",
    "CONSUMO": "DEBIT",
    "ESTORNO": "REFUND",
    "CONTRATO": "ALLOCATION",
}

_LEDGER_DESCRIPTION_MAP = {
    "COMPRA": "Compra de pacote de créditos",
    "CONSUMO": "Consumo de crédito em captura de evidência",
    "ESTORNO": "Estorno compensatório por falha de captura",
    "CONTRATO": "Alocação contratual de créditos",
}


@dataclass(frozen=True)
class WalletOperationResult:
    organization_id: str
    balance: int
    delta: int
    tipo: str
    reference_id: Optional[str]
    already_applied: bool = False


@dataclass(frozen=True)
class EnrichedLedgerEntry:
    id: str
    organization_id: str
    actor_user_id: str
    actor_name: str
    actor_email: Optional[str]
    operation: str  # PURCHASE | DEBIT | REFUND | ALLOCATION
    tipo: str  # COMPRA | CONSUMO | ESTORNO | CONTRATO
    amount: int
    reference_id: Optional[str]
    reason: str
    created_at: Optional[datetime]


class WalletService:
    def __init__(
        self,
        wallets: IWalletRepository,
        users: IUserRepository,
        tenant_transaction: Callable[[str], ContextManager],
        control_plane_transaction: Callable[[], ContextManager],
    ) -> None:
        self._wallets = wallets
        self._users = users
        self._tenant_transaction = tenant_transaction
        self._control_plane_transaction = control_plane_transaction

    def get_balance(self, org_id: str) -> int:
        with self._tenant_transaction(org_id) as cur:
            wallet = self._wallets.get_wallet(cur, org_id)
            if wallet is None:
                raise WalletNotFoundError("Carteira organizacional não encontrada.")
            return wallet.saldo

    def list_ledger(self, org_id: str) -> List[EnrichedLedgerEntry]:
        with self._tenant_transaction(org_id) as cur:
            rows = self._wallets.list_ledger(cur, org_id)

        actor_ids = list({row.actor_user_id for row in rows if row.actor_user_id})
        users_by_id = {}
        if actor_ids:
            with self._control_plane_transaction() as cp_cur:
                users_by_id = self._users.find_many_by_ids(cp_cur, actor_ids)

        enriched: List[EnrichedLedgerEntry] = []
        for row in rows:
            actor = users_by_id.get(row.actor_user_id)
            operation = _LEDGER_OPERATION_MAP.get(row.tipo, row.tipo)
            reason = _LEDGER_DESCRIPTION_MAP.get(row.tipo, "Movimentação de créditos")
            if row.reference_id:
                reason = f"{reason} ({row.reference_id})"
            enriched.append(
                EnrichedLedgerEntry(
                    id=row.id,
                    organization_id=row.organization_id,
                    actor_user_id=row.actor_user_id,
                    actor_name=actor.nome_completo if actor else "Membro da Organização",
                    actor_email=actor.email if actor else None,
                    operation=operation,
                    tipo=row.tipo,
                    amount=row.delta,
                    reference_id=row.reference_id,
                    reason=reason,
                    created_at=row.created_at,
                )
            )
        return enriched

    def reserve_credit(
        self,
        org_id: str,
        actor_user_id: str,
        record_id: str,
        amount: int = 1,
    ) -> WalletOperationResult:
        """Reserva `amount` crédito(s) com lock pessimista `SELECT ... FOR UPDATE` (ADR-003/012)."""
        if amount <= 0:
            raise InvalidCreditAmountError("A quantidade de créditos para reserva deve ser positiva.")

        with self._tenant_transaction(org_id) as cur:
            current_balance = self._wallets.get_balance_for_update(cur, org_id)
            if current_balance is None:
                raise WalletNotFoundError("Carteira organizacional não encontrada.")
            if current_balance < amount:
                raise InsufficientCreditsError(
                    "Saldo insuficiente na carteira compartilhada da organização."
                )

            new_balance = self._wallets.update_balance(cur, org_id, -amount)
            self._wallets.append_ledger(
                cur,
                org_id=org_id,
                actor_user_id=actor_user_id,
                delta=-amount,
                tipo="CONSUMO",
                reference_id=record_id,
            )

        log_event(
            logging.INFO,
            "wallet_credit_reserved",
            organization_id=org_id,
            actor_user_id=actor_user_id,
            record_id=record_id,
            delta=-amount,
            new_balance=new_balance,
        )
        return WalletOperationResult(
            organization_id=org_id,
            balance=new_balance,
            delta=-amount,
            tipo="CONSUMO",
            reference_id=record_id,
        )

    def refund_credit(
        self,
        org_id: str,
        actor_user_id: str,
        record_id: str,
        reason: str,
        amount: int = 1,
    ) -> WalletOperationResult:
        """Estorno compensatório idempotente com lock pessimista `FOR UPDATE` (ADR-003/012)."""
        if amount <= 0:
            raise InvalidCreditAmountError("A quantidade de créditos para estorno deve ser positiva.")

        with self._tenant_transaction(org_id) as cur:
            current_balance = self._wallets.get_balance_for_update(cur, org_id)
            if current_balance is None:
                raise WalletNotFoundError("Carteira organizacional não encontrada.")

            if record_id and self._wallets.has_ledger_entry(cur, org_id, "ESTORNO", record_id):
                log_event(
                    logging.INFO,
                    "wallet_credit_refund_already_applied",
                    organization_id=org_id,
                    actor_user_id=actor_user_id,
                    record_id=record_id,
                )
                return WalletOperationResult(
                    organization_id=org_id,
                    balance=current_balance,
                    delta=0,
                    tipo="ESTORNO",
                    reference_id=record_id,
                    already_applied=True,
                )

            new_balance = self._wallets.update_balance(cur, org_id, amount)
            self._wallets.append_ledger(
                cur,
                org_id=org_id,
                actor_user_id=actor_user_id,
                delta=amount,
                tipo="ESTORNO",
                reference_id=record_id,
            )

        log_event(
            logging.INFO,
            "wallet_credit_refunded",
            organization_id=org_id,
            actor_user_id=actor_user_id,
            record_id=record_id,
            reason=reason,
            delta=amount,
            new_balance=new_balance,
        )
        return WalletOperationResult(
            organization_id=org_id,
            balance=new_balance,
            delta=amount,
            tipo="ESTORNO",
            reference_id=record_id,
        )

    def credit_organization(
        self,
        org_id: str,
        actor_user_id: str,
        amount: int,
        tipo: str,
        reference_id: Optional[str],
    ) -> WalletOperationResult:
        """Credita a carteira da organização (`COMPRA` ou `CONTRATO`) com lock `FOR UPDATE`."""
        if amount <= 0:
            raise InvalidCreditAmountError("A quantidade de créditos deve ser positiva.")
        if tipo not in ("COMPRA", "CONTRATO"):
            raise ValueError("Tipo de crédito inválido. Use COMPRA ou CONTRATO.")

        with self._tenant_transaction(org_id) as cur:
            current_balance = self._wallets.get_balance_for_update(cur, org_id)
            if current_balance is None:
                self._wallets.create_wallet(cur, org_id, initial_balance=0)
                current_balance = self._wallets.get_balance_for_update(cur, org_id)
                assert current_balance is not None

            if reference_id and self._wallets.has_ledger_entry(cur, org_id, tipo, reference_id):
                return WalletOperationResult(
                    organization_id=org_id,
                    balance=current_balance,
                    delta=0,
                    tipo=tipo,
                    reference_id=reference_id,
                    already_applied=True,
                )

            new_balance = self._wallets.update_balance(cur, org_id, amount)
            self._wallets.append_ledger(
                cur,
                org_id=org_id,
                actor_user_id=actor_user_id,
                delta=amount,
                tipo=tipo,
                reference_id=reference_id,
            )

        log_event(
            logging.INFO,
            "wallet_credited",
            organization_id=org_id,
            actor_user_id=actor_user_id,
            tipo=tipo,
            reference_id=reference_id,
            delta=amount,
            new_balance=new_balance,
        )
        return WalletOperationResult(
            organization_id=org_id,
            balance=new_balance,
            delta=amount,
            tipo=tipo,
            reference_id=reference_id,
        )

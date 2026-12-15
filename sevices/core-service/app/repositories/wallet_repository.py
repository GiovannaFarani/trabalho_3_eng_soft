"""WalletRepository (NR2 / ADR-003 / ADR-012 / ADR-018) - camada de DADOS (SRP).

Responsabilidade ÚNICA: executar SQL nas tabelas `credit_wallets` e `credit_ledger`.
O controle de concorrência usa lock pessimista no PostgreSQL
(`SELECT saldo FROM credit_wallets WHERE organization_id = %s FOR UPDATE`) para
evitar race conditions quando múltiplos membros iniciam capturas simultâneas.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional


@dataclass(frozen=True)
class Wallet:
    organization_id: str
    saldo: int
    updated_at: Optional[datetime] = None


@dataclass(frozen=True)
class CreditLedgerRow:
    id: str
    organization_id: str
    actor_user_id: str
    delta: int
    tipo: str
    reference_id: Optional[str]
    created_at: Optional[datetime] = None


class IWalletRepository(ABC):
    @abstractmethod
    def create_wallet(
        self, cur, org_id: str, initial_balance: int = 0
    ) -> Wallet: ...

    @abstractmethod
    def get_wallet(self, cur, org_id: str) -> Optional[Wallet]: ...

    @abstractmethod
    def get_balance_for_update(self, cur, org_id: str) -> Optional[int]:
        """Executa SELECT saldo ... FOR UPDATE para travar a linha na transação."""

    @abstractmethod
    def update_balance(self, cur, org_id: str, delta: int) -> int:
        """Soma `delta` (positivo ou negativo) e retorna o novo saldo."""

    @abstractmethod
    def append_ledger(
        self,
        cur,
        org_id: str,
        actor_user_id: str,
        delta: int,
        tipo: str,
        reference_id: Optional[str],
    ) -> CreditLedgerRow: ...

    @abstractmethod
    def has_ledger_entry(
        self, cur, org_id: str, tipo: str, reference_id: str
    ) -> bool: ...

    @abstractmethod
    def list_ledger(self, cur, org_id: str) -> List[CreditLedgerRow]: ...


class PgWalletRepository(IWalletRepository):
    def create_wallet(
        self, cur, org_id: str, initial_balance: int = 0
    ) -> Wallet:
        cur.execute(
            """
            INSERT INTO credit_wallets (organization_id, saldo)
            VALUES (%s, %s)
            ON CONFLICT (organization_id) DO NOTHING
            """,
            (org_id, initial_balance),
        )
        wallet = self.get_wallet(cur, org_id)
        assert wallet is not None
        return wallet

    def get_wallet(self, cur, org_id: str) -> Optional[Wallet]:
        cur.execute(
            """
            SELECT organization_id, saldo, updated_at
            FROM credit_wallets
            WHERE organization_id = %s
            """,
            (org_id,),
        )
        row = cur.fetchone()
        if not row:
            return None
        return Wallet(
            organization_id=str(row["organization_id"]),
            saldo=int(row["saldo"]),
            updated_at=row.get("updated_at"),
        )

    def get_balance_for_update(self, cur, org_id: str) -> Optional[int]:
        cur.execute(
            "SELECT saldo FROM credit_wallets WHERE organization_id = %s FOR UPDATE",
            (org_id,),
        )
        row = cur.fetchone()
        return int(row["saldo"]) if row else None

    def update_balance(self, cur, org_id: str, delta: int) -> int:
        cur.execute(
            """
            UPDATE credit_wallets
            SET saldo = saldo + %s, updated_at = CURRENT_TIMESTAMP
            WHERE organization_id = %s
            RETURNING saldo
            """,
            (delta, org_id),
        )
        row = cur.fetchone()
        return int(row["saldo"])

    def append_ledger(
        self,
        cur,
        org_id: str,
        actor_user_id: str,
        delta: int,
        tipo: str,
        reference_id: Optional[str],
    ) -> CreditLedgerRow:
        cur.execute(
            """
            INSERT INTO credit_ledger (organization_id, actor_user_id, delta, tipo, reference_id)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id, organization_id, actor_user_id, delta, tipo, reference_id, created_at
            """,
            (org_id, actor_user_id, delta, tipo, reference_id),
        )
        row = cur.fetchone()
        return CreditLedgerRow(
            id=str(row["id"]),
            organization_id=str(row["organization_id"]),
            actor_user_id=str(row["actor_user_id"]),
            delta=int(row["delta"]),
            tipo=row["tipo"],
            reference_id=row.get("reference_id"),
            created_at=row.get("created_at"),
        )

    def has_ledger_entry(
        self, cur, org_id: str, tipo: str, reference_id: str
    ) -> bool:
        cur.execute(
            """
            SELECT 1
            FROM credit_ledger
            WHERE organization_id = %s AND tipo = %s AND reference_id = %s
            LIMIT 1
            """,
            (org_id, tipo, reference_id),
        )
        return cur.fetchone() is not None

    def list_ledger(self, cur, org_id: str) -> List[CreditLedgerRow]:
        cur.execute(
            """
            SELECT id, organization_id, actor_user_id, delta, tipo, reference_id, created_at
            FROM credit_ledger
            WHERE organization_id = %s
            ORDER BY created_at DESC
            """,
            (org_id,),
        )
        return [
            CreditLedgerRow(
                id=str(row["id"]),
                organization_id=str(row["organization_id"]),
                actor_user_id=str(row["actor_user_id"]),
                delta=int(row["delta"]),
                tipo=row["tipo"],
                reference_id=row.get("reference_id"),
                created_at=row.get("created_at"),
            )
            for row in cur.fetchall()
        ]

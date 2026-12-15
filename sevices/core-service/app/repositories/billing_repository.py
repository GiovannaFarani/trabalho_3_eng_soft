"""BillingRepository (REQ 05, 06, 07 / ADR-008 / ADR-015) - camada de DADOS (SRP).

Responsabilidade ÚNICA: executar SQL nas tabelas `credit_packages` e `orders`.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import List, Optional


@dataclass(frozen=True)
class CreditPackage:
    id: str
    nome: str
    quantidade_creditos: int
    valor_unitario: Decimal
    valor_total: Decimal
    descricao_beneficios: str


@dataclass(frozen=True)
class NewPaymentOrder:
    organization_id: str
    actor_user_id: str
    package_id: str
    valor_total: Decimal
    metodo_pagamento: str  # 'PIX_VERIDT' | 'MERCADO_PAGO' | 'CONTRATO'
    status: str  # 'PENDENTE' | 'PAGO' | 'CANCELADO'
    idempotency_key: str
    nome_completo: str
    email: str
    telefone: str
    cpf_cnpj: str
    cep: str
    endereco: str
    numero: str
    complemento: Optional[str]
    bairro: str
    cidade: str
    estado: str
    pix_qr_code: Optional[str] = None
    pix_copia_cola: Optional[str] = None


@dataclass(frozen=True)
class PaymentOrderRecord:
    id: str
    organization_id: str
    actor_user_id: str
    package_id: str
    valor_total: Decimal
    metodo_pagamento: str
    status: str
    idempotency_key: str
    nome_completo: str
    email: str
    telefone: str
    cpf_cnpj: str
    cep: str
    endereco: str
    numero: str
    complemento: Optional[str]
    bairro: str
    cidade: str
    estado: str
    pix_qr_code: Optional[str]
    pix_copia_cola: Optional[str]
    created_at: Optional[datetime] = None


class IBillingRepository(ABC):
    @abstractmethod
    def list_packages(self, cur) -> List[CreditPackage]: ...

    @abstractmethod
    def find_package_by_id(self, cur, package_id: str) -> Optional[CreditPackage]: ...

    @abstractmethod
    def create_order(self, cur, order: NewPaymentOrder) -> PaymentOrderRecord: ...

    @abstractmethod
    def find_order_by_id(
        self, cur, order_id: str, org_id: Optional[str] = None
    ) -> Optional[PaymentOrderRecord]: ...

    @abstractmethod
    def find_order_by_idempotency_key(
        self, cur, idempotency_key: str
    ) -> Optional[PaymentOrderRecord]: ...

    @abstractmethod
    def lock_order_for_update(
        self, cur, order_id: str
    ) -> Optional[PaymentOrderRecord]: ...

    @abstractmethod
    def mark_order_paid(self, cur, order_id: str) -> PaymentOrderRecord: ...


_ORDER_COLUMNS = (
    "id, organization_id, actor_user_id, package_id, valor_total, "
    "metodo_pagamento, status, idempotency_key, nome_completo, email, "
    "telefone, cpf_cnpj, cep, endereco, numero, complemento, bairro, "
    "cidade, estado, pix_qr_code, pix_copia_cola, created_at"
)


def _to_package(row) -> CreditPackage:
    return CreditPackage(
        id=str(row["id"]),
        nome=row["nome"],
        quantidade_creditos=int(row["quantidade_creditos"]),
        valor_unitario=Decimal(str(row["valor_unitario"])),
        valor_total=Decimal(str(row["valor_total"])),
        descricao_beneficios=row["descricao_beneficios"],
    )


def _to_order(row) -> PaymentOrderRecord:
    return PaymentOrderRecord(
        id=str(row["id"]),
        organization_id=str(row["organization_id"]),
        actor_user_id=str(row["actor_user_id"]),
        package_id=str(row["package_id"]),
        valor_total=Decimal(str(row["valor_total"])),
        metodo_pagamento=row["metodo_pagamento"],
        status=row["status"],
        idempotency_key=row["idempotency_key"],
        nome_completo=row["nome_completo"],
        email=row["email"],
        telefone=row["telefone"],
        cpf_cnpj=row["cpf_cnpj"],
        cep=row["cep"],
        endereco=row["endereco"],
        numero=row["numero"],
        complemento=row.get("complemento"),
        bairro=row["bairro"],
        cidade=row["cidade"],
        estado=row["estado"],
        pix_qr_code=row.get("pix_qr_code"),
        pix_copia_cola=row.get("pix_copia_cola"),
        created_at=row.get("created_at"),
    )


class PgBillingRepository(IBillingRepository):
    def list_packages(self, cur) -> List[CreditPackage]:
        cur.execute(
            """
            SELECT id, nome, quantidade_creditos, valor_unitario, valor_total, descricao_beneficios
            FROM credit_packages
            ORDER BY quantidade_creditos ASC
            """
        )
        return [_to_package(row) for row in cur.fetchall()]

    def find_package_by_id(self, cur, package_id: str) -> Optional[CreditPackage]:
        cur.execute(
            """
            SELECT id, nome, quantidade_creditos, valor_unitario, valor_total, descricao_beneficios
            FROM credit_packages
            WHERE UPPER(id) = UPPER(%s)
            """,
            (package_id,),
        )
        row = cur.fetchone()
        return _to_package(row) if row else None

    def create_order(self, cur, order: NewPaymentOrder) -> PaymentOrderRecord:
        cur.execute(
            f"""
            INSERT INTO orders (
                organization_id, actor_user_id, package_id, valor_total,
                metodo_pagamento, status, idempotency_key,
                nome_completo, email, telefone, cpf_cnpj, cep,
                endereco, numero, complemento, bairro, cidade, estado,
                pix_qr_code, pix_copia_cola
            )
            VALUES (
                %s, %s, %s, %s,
                %s, %s, %s,
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s, %s,
                %s, %s
            )
            RETURNING {_ORDER_COLUMNS}
            """,
            (
                order.organization_id,
                order.actor_user_id,
                order.package_id,
                order.valor_total,
                order.metodo_pagamento,
                order.status,
                order.idempotency_key,
                order.nome_completo,
                order.email,
                order.telefone,
                order.cpf_cnpj,
                order.cep,
                order.endereco,
                order.numero,
                order.complemento,
                order.bairro,
                order.cidade,
                order.estado,
                order.pix_qr_code,
                order.pix_copia_cola,
            ),
        )
        return _to_order(cur.fetchone())

    def find_order_by_id(
        self, cur, order_id: str, org_id: Optional[str] = None
    ) -> Optional[PaymentOrderRecord]:
        if org_id:
            cur.execute(
                f"SELECT {_ORDER_COLUMNS} FROM orders WHERE id = %s AND organization_id = %s",
                (order_id, org_id),
            )
        else:
            cur.execute(f"SELECT {_ORDER_COLUMNS} FROM orders WHERE id = %s", (order_id,))
        row = cur.fetchone()
        return _to_order(row) if row else None

    def find_order_by_idempotency_key(
        self, cur, idempotency_key: str
    ) -> Optional[PaymentOrderRecord]:
        cur.execute(
            f"SELECT {_ORDER_COLUMNS} FROM orders WHERE idempotency_key = %s",
            (idempotency_key,),
        )
        row = cur.fetchone()
        return _to_order(row) if row else None

    def lock_order_for_update(
        self, cur, order_id: str
    ) -> Optional[PaymentOrderRecord]:
        cur.execute(
            f"SELECT {_ORDER_COLUMNS} FROM orders WHERE id = %s FOR UPDATE",
            (order_id,),
        )
        row = cur.fetchone()
        return _to_order(row) if row else None

    def mark_order_paid(self, cur, order_id: str) -> PaymentOrderRecord:
        cur.execute(
            f"""
            UPDATE orders
            SET status = 'PAGO'
            WHERE id = %s
            RETURNING {_ORDER_COLUMNS}
            """,
            (order_id,),
        )
        return _to_order(cur.fetchone())

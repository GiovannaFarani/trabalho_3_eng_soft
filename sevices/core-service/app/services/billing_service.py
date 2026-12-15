"""BillingService (REQ 05, REQ 06, REQ 07, ADR-008, ADR-015, ADR-019) - SRP + OCP + DIP.

Responsabilidade ÚNICA: regras de negócio de compra de pacotes de créditos,
validação de dados de faturamento do Apêndice A, integração desacoplada com
gateways (`IPaymentGateway`), processamento seguro e idempotente de webhooks
com HMAC-SHA256 (ADR-008), publicação do evento `credit_purchase_confirmed`
no RabbitMQ (REQ 07) e alocação contratual On-Premises (ADR-015/019).

Este módulo NÃO importa FastAPI, psycopg2, pika, qrcode nem httpx.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import hmac
import logging
import re
from typing import Any, Callable, ContextManager, Dict, List, Mapping, Optional
import uuid

from app.domain.errors import (
    BillingGatewayDisabledError,
    InvalidBillingDataError,
    InvalidCreditAmountError,
    InvalidWebhookSignatureError,
    MessagePublishError,
    OrderNotFoundError,
    OrganizationNotFoundError,
    PackageNotFoundError,
    UnsupportedPaymentMethodError,
)
from app.logging_config import log_event
from app.messaging.publisher import IMessagePublisher
from app.payments.gateway import IPaymentGateway, PaymentChargeRequest
from app.repositories.billing_repository import (
    CreditPackage,
    IBillingRepository,
    NewPaymentOrder,
    PaymentOrderRecord,
)
from app.repositories.organization_repository import IOrganizationRepository
from app.repositories.wallet_repository import IWalletRepository

_ORDER_STATUS_TO_API = {
    "PENDENTE": "PENDING",
    "PAGO": "PAID",
    "CANCELADO": "FAILED",
}

_PAYMENT_METHOD_NORMALIZATION = {
    "VERIDT_PIX": "PIX_VERIDT",
    "PIX_VERIDT": "PIX_VERIDT",
    "MERCADO_PAGO": "MERCADO_PAGO",
    "CONTRATO": "CONTRATO",
    "CONTRACT": "CONTRATO",
}

_PAYMENT_METHOD_TO_API = {
    "PIX_VERIDT": "VERIDT_PIX",
    "MERCADO_PAGO": "MERCADO_PAGO",
    "CONTRATO": "CONTRATO",
}

_APPROVED_WEBHOOK_STATUSES = {"PAID", "PAGO", "APPROVED", "CONFIRMED", "COMPLETED"}


@dataclass(frozen=True)
class CreateOrderCommand:
    package_id: str
    payment_method: str
    nome_completo: str
    email: str
    telefone: str
    cpf: str
    cep: str
    endereco: str
    numero: str
    complemento: str
    bairro: str
    cidade: str
    estado: str
    cnpj: Optional[str] = None


@dataclass(frozen=True)
class OrderView:
    order_id: str
    status: str  # PENDING | PAID | FAILED
    payment_method: str  # VERIDT_PIX | MERCADO_PAGO | CONTRATO
    amount_brl: Decimal
    credits: int
    pix_copy_paste: Optional[str]
    pix_qr_code_base64: Optional[str]
    mercado_pago_url: Optional[str]
    expires_at: Optional[datetime]
    credit_balance: Optional[int] = None


@dataclass(frozen=True)
class WebhookProcessResult:
    order_id: str
    external_payment_id: str
    status: str
    credits_added: int
    new_balance: int
    already_processed: bool = False


@dataclass(frozen=True)
class ContractualAllocationResult:
    organization_id: str
    credits_added: int
    new_balance: int
    reference_id: str


def _only_digits(value: Optional[str]) -> str:
    return re.sub(r"\D", "", value or "")


def _format_brl_str(value: Decimal) -> str:
    return f"{value:.2f}".replace(".", ",")


def _validate_and_normalize_billing_data(cmd: CreateOrderCommand) -> Dict[str, str]:
    nome = (cmd.nome_completo or "").strip()
    if len(nome) < 3:
        raise InvalidBillingDataError("Informe o nome completo para faturamento.")

    email = (cmd.email or "").strip().lower()
    if not email or "@" not in email:
        raise InvalidBillingDataError("Informe um e-mail válido para faturamento.")

    phone_digits = _only_digits(cmd.telefone)
    if len(phone_digits) < 10 or len(phone_digits) > 13:
        raise InvalidBillingDataError("Informe um telefone válido com DDD.")

    raw_doc = (cmd.cnpj or "").strip() or (cmd.cpf or "").strip()
    doc_digits = _only_digits(raw_doc)
    if len(doc_digits) == 11:
        cpf_cnpj = f"{doc_digits[:3]}.{doc_digits[3:6]}.{doc_digits[6:9]}-{doc_digits[9:]}"
    elif len(doc_digits) == 14:
        cpf_cnpj = (
            f"{doc_digits[:2]}.{doc_digits[2:5]}.{doc_digits[5:8]}/"
            f"{doc_digits[8:12]}-{doc_digits[12:]}"
        )
    else:
        raise InvalidBillingDataError("Informe um CPF (11 dígitos) ou CNPJ (14 dígitos) válido.")

    cep_digits = _only_digits(cmd.cep)
    if len(cep_digits) != 8:
        raise InvalidBillingDataError("Informe um CEP válido com 8 dígitos.")
    cep = f"{cep_digits[:5]}-{cep_digits[5:]}"

    endereco = (cmd.endereco or "").strip()
    if not endereco:
        raise InvalidBillingDataError("Informe o endereço para faturamento.")

    numero = (cmd.numero or "").strip()
    if not numero:
        raise InvalidBillingDataError("Informe o número do endereço.")

    bairro = (cmd.bairro or "").strip()
    if not bairro:
        raise InvalidBillingDataError("Informe o bairro.")

    cidade = (cmd.cidade or "").strip()
    if not cidade:
        raise InvalidBillingDataError("Informe a cidade.")

    estado = (cmd.estado or "").strip().upper()
    if len(estado) < 2:
        raise InvalidBillingDataError("Informe o estado (UF).")

    complemento = (cmd.complemento or "").strip()

    return {
        "nome_completo": nome,
        "email": email,
        "telefone": (cmd.telefone or "").strip(),
        "cpf_cnpj": cpf_cnpj,
        "cep": cep,
        "endereco": endereco,
        "numero": numero,
        "complemento": complemento,
        "bairro": bairro,
        "cidade": cidade,
        "estado": estado,
    }


def _to_order_view(
    order: PaymentOrderRecord,
    credits: int,
    credit_balance: Optional[int] = None,
    expires_at: Optional[datetime] = None,
) -> OrderView:
    api_method = _PAYMENT_METHOD_TO_API.get(order.metodo_pagamento, order.metodo_pagamento)
    api_status = _ORDER_STATUS_TO_API.get(order.status, order.status)

    is_mp = order.metodo_pagamento == "MERCADO_PAGO"
    pix_copy_paste = None if is_mp else order.pix_copia_cola
    mercado_pago_url = order.pix_copia_cola if is_mp else None

    resolved_expires = expires_at
    if resolved_expires is None and order.created_at is not None and order.status == "PENDENTE":
        resolved_expires = order.created_at + timedelta(minutes=30)

    return OrderView(
        order_id=order.id,
        status=api_status,
        payment_method=api_method,
        amount_brl=order.valor_total,
        credits=credits,
        pix_copy_paste=pix_copy_paste,
        pix_qr_code_base64=order.pix_qr_code,
        mercado_pago_url=mercado_pago_url,
        expires_at=resolved_expires,
        credit_balance=credit_balance,
    )


class BillingService:
    def __init__(
        self,
        billing: IBillingRepository,
        wallets: IWalletRepository,
        organizations: IOrganizationRepository,
        gateways: Mapping[str, IPaymentGateway],
        publisher: IMessagePublisher,
        transaction: Callable[[], ContextManager],
        tenant_transaction: Callable[[str], ContextManager],
        webhook_secret: str,
        billing_gateway_enabled: bool = True,
        events_queue: str = "veridt_events_queue",
        id_factory: Callable[[], str] = lambda: uuid.uuid4().hex,
    ) -> None:
        self._billing = billing
        self._wallets = wallets
        self._organizations = organizations
        self._gateways = dict(gateways)
        self._publisher = publisher
        self._transaction = transaction
        self._tenant_transaction = tenant_transaction
        self._webhook_secret = webhook_secret
        self._billing_gateway_enabled = billing_gateway_enabled
        self._events_queue = events_queue
        self._id_factory = id_factory

    @property
    def billing_gateway_enabled(self) -> bool:
        return self._billing_gateway_enabled

    # ------------------------------------------------------------ REQ 05
    def list_packages(self) -> List[CreditPackage]:
        with self._transaction() as cur:
            return self._billing.list_packages(cur)

    # ------------------------------------------------------------ REQ 05 / 06
    def create_order(
        self,
        org_id: str,
        actor_user_id: str,
        cmd: CreateOrderCommand,
        idempotency_key: Optional[str] = None,
    ) -> OrderView:
        if not self._billing_gateway_enabled:
            raise BillingGatewayDisabledError(
                "Checkout via gateway externo está desabilitado no modo On-Premises "
                "(BILLING_GATEWAY_ENABLED=false). Utilize a alocação contratual de créditos."
            )

        normalized_method = _PAYMENT_METHOD_NORMALIZATION.get(
            (cmd.payment_method or "").strip().upper()
        )
        if not normalized_method or normalized_method == "CONTRATO":
            raise UnsupportedPaymentMethodError(
                f"Método de pagamento não suportado para checkout: '{cmd.payment_method}'."
            )

        gateway = self._gateways.get(normalized_method)
        if gateway is None:
            raise UnsupportedPaymentMethodError(
                f"Gateway de pagamento não configurado para '{normalized_method}'."
            )

        billing_data = _validate_and_normalize_billing_data(cmd)
        resolved_idem_key = (idempotency_key or "").strip() or f"ord-{self._id_factory()}"

        with self._transaction() as cur:
            existing = self._billing.find_order_by_idempotency_key(cur, resolved_idem_key)
            if existing is not None and existing.organization_id == org_id:
                pkg = self._billing.find_package_by_id(cur, existing.package_id)
                return _to_order_view(
                    existing,
                    credits=pkg.quantidade_creditos if pkg else 0,
                )

            org = self._organizations.find_by_id(cur, org_id)
            if org is None:
                raise OrganizationNotFoundError("Organização não encontrada.")

            package = self._billing.find_package_by_id(cur, cmd.package_id.strip())
            if package is None:
                raise PackageNotFoundError(f"Pacote de créditos '{cmd.package_id}' não encontrado.")

        # Aciona o gateway injetado (DIP/OCP) fora do lock de banco
        charge = gateway.create_charge(
            PaymentChargeRequest(
                order_reference=resolved_idem_key,
                organization_id=org_id,
                package_id=package.id,
                package_name=package.nome,
                credits=package.quantidade_creditos,
                amount_brl=package.valor_total,
                payer_name=billing_data["nome_completo"],
                payer_email=billing_data["email"],
                payer_document=billing_data["cpf_cnpj"],
            )
        )

        # Persiste payload PIX ou URL do Mercado Pago na tabela `orders`
        stored_copia_cola = (
            charge.mercado_pago_url
            if charge.metodo_pagamento_db == "MERCADO_PAGO"
            else charge.pix_copy_paste
        )

        with self._transaction() as cur:
            order = self._billing.create_order(
                cur,
                NewPaymentOrder(
                    organization_id=org_id,
                    actor_user_id=actor_user_id,
                    package_id=package.id,
                    valor_total=package.valor_total,
                    metodo_pagamento=charge.metodo_pagamento_db,
                    status=charge.status_db,
                    idempotency_key=resolved_idem_key,
                    nome_completo=billing_data["nome_completo"],
                    email=billing_data["email"],
                    telefone=billing_data["telefone"],
                    cpf_cnpj=billing_data["cpf_cnpj"],
                    cep=billing_data["cep"],
                    endereco=billing_data["endereco"],
                    numero=billing_data["numero"],
                    complemento=billing_data["complemento"],
                    bairro=billing_data["bairro"],
                    cidade=billing_data["cidade"],
                    estado=billing_data["estado"],
                    pix_qr_code=charge.pix_qr_code_base64,
                    pix_copia_cola=stored_copia_cola,
                ),
            )

        log_event(
            logging.INFO,
            "payment_order_created",
            organization_id=org_id,
            actor_user_id=actor_user_id,
            order_id=order.id,
            package_id=package.id,
            payment_method=order.metodo_pagamento,
            amount_brl=float(order.valor_total),
        )
        return _to_order_view(
            order,
            credits=package.quantidade_creditos,
            expires_at=charge.expires_at,
        )

    def get_order(self, org_id: str, order_id: str) -> OrderView:
        with self._transaction() as cur:
            order = self._billing.find_order_by_id(cur, order_id, org_id=org_id)
            if order is None:
                raise OrderNotFoundError("Pedido de pagamento não encontrado.")
            package = self._billing.find_package_by_id(cur, order.package_id)

        balance: Optional[int] = None
        if order.status == "PAGO":
            with self._tenant_transaction(org_id) as tcur:
                wallet = self._wallets.get_wallet(tcur, org_id)
                balance = wallet.saldo if wallet else 0

        return _to_order_view(
            order,
            credits=package.quantidade_creditos if package else 0,
            credit_balance=balance,
        )

    # ------------------------------------------------------------ ADR-008 + REQ 06/07
    def verify_webhook_signature(
        self, raw_body: bytes, signature_header: Optional[str]
    ) -> None:
        if not signature_header or not signature_header.strip():
            raise InvalidWebhookSignatureError("Assinatura HMAC-SHA256 ausente no header.")

        provided = signature_header.strip()
        if provided.lower().startswith("sha256="):
            provided = provided[7:].strip()

        expected = hmac.new(
            self._webhook_secret.encode("utf-8"),
            raw_body,
            hashlib.sha256,
        ).hexdigest()

        if not hmac.compare_digest(provided.lower(), expected.lower()):
            raise InvalidWebhookSignatureError("Assinatura HMAC-SHA256 do webhook inválida.")

    def process_payment_webhook(
        self,
        raw_body: bytes,
        signature_header: Optional[str],
        payload: Dict[str, Any],
        correlation_id: Optional[str] = None,
    ) -> WebhookProcessResult:
        """Valida HMAC-SHA256 (ADR-008), garante idempotência, credita carteira ACID e dispara REQ 07."""
        self.verify_webhook_signature(raw_body, signature_header)

        order_id = str(payload.get("order_id") or payload.get("orderId") or "").strip()
        external_payment_id = str(
            payload.get("external_payment_id") or payload.get("externalPaymentId") or ""
        ).strip()
        raw_status = str(payload.get("status") or "PAID").strip().upper()

        if not order_id:
            raise InvalidBillingDataError("Campo obrigatório 'order_id' ausente no webhook.")
        if not external_payment_id:
            raise InvalidBillingDataError(
                "Campo obrigatório 'external_payment_id' ausente no webhook."
            )

        if raw_status not in _APPROVED_WEBHOOK_STATUSES:
            with self._transaction() as cur:
                order = self._billing.find_order_by_id(cur, order_id)
                if order is None:
                    raise OrderNotFoundError("Pedido de pagamento não encontrado.")
            with self._tenant_transaction(order.organization_id) as tcur:
                wallet = self._wallets.get_wallet(tcur, order.organization_id)
                balance = wallet.saldo if wallet else 0
            return WebhookProcessResult(
                order_id=order.id,
                external_payment_id=external_payment_id,
                status=raw_status,
                credits_added=0,
                new_balance=balance,
                already_processed=False,
            )

        # 1. Travamento do pedido no Control Plane e verificação de idempotência
        already_paid = False
        with self._transaction() as cur:
            order = self._billing.lock_order_for_update(cur, order_id)
            if order is None:
                raise OrderNotFoundError("Pedido de pagamento não encontrado.")
            package = self._billing.find_package_by_id(cur, order.package_id)
            if package is None:
                raise PackageNotFoundError(f"Pacote '{order.package_id}' não encontrado.")
            org = self._organizations.find_by_id(cur, order.organization_id)
            org_name = org.nome if org else "Sua Organização"

            if order.status == "PAGO":
                already_paid = True
            else:
                self._billing.mark_order_paid(cur, order.id)

        # 2. Crédito ACID na carteira da organização (com lock FOR UPDATE + idempotência por external_payment_id)
        with self._tenant_transaction(order.organization_id) as tcur:
            current_balance = self._wallets.get_balance_for_update(tcur, order.organization_id)
            if current_balance is None:
                self._wallets.create_wallet(tcur, order.organization_id, initial_balance=0)
                current_balance = self._wallets.get_balance_for_update(tcur, order.organization_id)
                assert current_balance is not None

            duplicate_external = self._wallets.has_ledger_entry(
                tcur, order.organization_id, "COMPRA", external_payment_id
            )
            if already_paid or duplicate_external:
                log_event(
                    logging.INFO,
                    "payment_webhook_idempotent_replay",
                    organization_id=order.organization_id,
                    order_id=order.id,
                    external_payment_id=external_payment_id,
                )
                return WebhookProcessResult(
                    order_id=order.id,
                    external_payment_id=external_payment_id,
                    status="PAID",
                    credits_added=0,
                    new_balance=current_balance,
                    already_processed=True,
                )

            new_balance = self._wallets.update_balance(
                tcur, order.organization_id, package.quantidade_creditos
            )
            self._wallets.append_ledger(
                tcur,
                org_id=order.organization_id,
                actor_user_id=order.actor_user_id,
                delta=package.quantidade_creditos,
                tipo="COMPRA",
                reference_id=external_payment_id,
            )

        # 3. Publica evento `credit_purchase_confirmed` no RabbitMQ (REQ 07)
        event_payload = {
            "eventType": "credit_purchase_confirmed",
            "orderId": order.id,
            "externalPaymentId": external_payment_id,
            "organizationId": order.organization_id,
            "organization_id": order.organization_id,
            "organizationName": org_name,
            "email": order.email,
            "nome": order.nome_completo,
            "packageName": package.nome,
            "creditsAdded": package.quantidade_creditos,
            "newBalance": new_balance,
            "amountPaid": _format_brl_str(order.valor_total),
            "correlationId": correlation_id,
        }
        try:
            self._publisher.publish(
                self._events_queue,
                event_payload,
                correlation_id=correlation_id,
            )
            log_event(
                logging.INFO,
                "credit_purchase_confirmed_published",
                organization_id=order.organization_id,
                order_id=order.id,
                external_payment_id=external_payment_id,
                credits_added=package.quantidade_creditos,
                new_balance=new_balance,
            )
        except MessagePublishError as exc:
            log_event(
                logging.ERROR,
                "credit_purchase_confirmed_publish_failed",
                organization_id=order.organization_id,
                order_id=order.id,
                error=str(exc),
            )

        return WebhookProcessResult(
            order_id=order.id,
            external_payment_id=external_payment_id,
            status="PAID",
            credits_added=package.quantidade_creditos,
            new_balance=new_balance,
            already_processed=False,
        )

    # ------------------------------------------------------------ ADR-015 / ADR-019 (On-Premises)
    def allocate_contractual_credits(
        self,
        org_id: str,
        actor_user_id: str,
        amount: int,
        reference_id: Optional[str] = None,
    ) -> ContractualAllocationResult:
        """Alocação contratual de créditos para ambientes On-Premises (BILLING_GATEWAY_ENABLED=false)."""
        if self._billing_gateway_enabled:
            raise BillingGatewayDisabledError(
                "Alocação contratual direta só é permitida quando BILLING_GATEWAY_ENABLED=false."
            )
        if amount <= 0:
            raise InvalidCreditAmountError("A quantidade de créditos deve ser positiva.")

        gateway = self._gateways.get("CONTRATO")
        if gateway is None:
            raise UnsupportedPaymentMethodError("Gateway contratual não configurado.")

        resolved_ref = (reference_id or "").strip() or f"CONTRATO-{self._id_factory()[:8].upper()}"

        with self._transaction() as cur:
            org = self._organizations.find_by_id(cur, org_id)
            if org is None:
                raise OrganizationNotFoundError("Organização não encontrada.")

        gateway.create_charge(
            PaymentChargeRequest(
                order_reference=resolved_ref,
                organization_id=org_id,
                package_id="CONTRATO",
                package_name="Alocação Contratual",
                credits=amount,
                amount_brl=Decimal("0.00"),
                payer_name=org.nome,
                payer_email="",
                payer_document="",
            )
        )

        with self._tenant_transaction(org_id) as tcur:
            current_balance = self._wallets.get_balance_for_update(tcur, org_id)
            if current_balance is None:
                self._wallets.create_wallet(tcur, org_id, initial_balance=0)
                current_balance = self._wallets.get_balance_for_update(tcur, org_id)
                assert current_balance is not None

            if self._wallets.has_ledger_entry(tcur, org_id, "CONTRATO", resolved_ref):
                return ContractualAllocationResult(
                    organization_id=org_id,
                    credits_added=0,
                    new_balance=current_balance,
                    reference_id=resolved_ref,
                )

            new_balance = self._wallets.update_balance(tcur, org_id, amount)
            self._wallets.append_ledger(
                tcur,
                org_id=org_id,
                actor_user_id=actor_user_id,
                delta=amount,
                tipo="CONTRATO",
                reference_id=resolved_ref,
            )

        log_event(
            logging.INFO,
            "contractual_credits_allocated",
            organization_id=org_id,
            actor_user_id=actor_user_id,
            credits_added=amount,
            new_balance=new_balance,
            reference_id=resolved_ref,
        )
        return ContractualAllocationResult(
            organization_id=org_id,
            credits_added=amount,
            new_balance=new_balance,
            reference_id=resolved_ref,
        )

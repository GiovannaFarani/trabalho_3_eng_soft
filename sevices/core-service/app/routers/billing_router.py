"""BillingController (REQ 05, REQ 06, REQ 07, ADR-008, ADR-015, ADR-019) - camada HTTP do SRP.

Endpoints:
  - GET  /api/billing/packages          -> pacotes Básico, Médio e Premium (Decisão D2)
  - POST /api/billing/orders            -> cria pedido PIX Veridt ou Mercado Pago (ORG_ADMIN)
  - GET  /api/billing/orders/{order_id} -> consulta status do pedido + saldo atualizado (ORG_ADMIN)
  - POST /api/billing/webhooks/payment  -> webhook assíncrono com HMAC-SHA256 e idempotência
  - POST /api/billing/allocations       -> alocação contratual On-Premises (BILLING_GATEWAY_ENABLED=false)
"""
import json
from typing import List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status

from app.dependencies import get_billing_service
from app.domain.errors import (
    BillingGatewayDisabledError,
    InvalidBillingDataError,
    InvalidCreditAmountError,
    InvalidWebhookSignatureError,
    OrderNotFoundError,
    OrganizationNotFoundError,
    PackageNotFoundError,
    PaymentGatewayError,
    UnsupportedPaymentMethodError,
)
from app.logging_config import get_correlation_id
from app.schemas import (
    ContractualAllocationRequest,
    ContractualAllocationResponse,
    CreatePaymentOrderRequest,
    CreditPackageResponse,
    PaymentOrderResponse,
    PaymentWebhookResponse,
)
from app.security.auth import AuthenticatedUser, get_current_user, require_org_roles
from app.services.billing_service import BillingService, CreateOrderCommand, OrderView

router = APIRouter(prefix="/api/billing", tags=["Créditos & Pagamentos (REQ 05, 06, 07)"])


def _require_org_id(user: AuthenticatedUser) -> str:
    if not user.org_id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Token sem contexto organizacional (org_id).",
        )
    return user.org_id


def _to_order_response(view: OrderView) -> PaymentOrderResponse:
    return PaymentOrderResponse(
        order_id=view.order_id,
        id=view.order_id,
        status=view.status,
        payment_method=view.payment_method,
        amount_brl=float(view.amount_brl),
        credits=view.credits,
        pix_copy_paste=view.pix_copy_paste,
        pix_qr_code_base64=view.pix_qr_code_base64,
        mercado_pago_url=view.mercado_pago_url,
        expires_at=view.expires_at.isoformat() if view.expires_at else None,
        credit_balance=view.credit_balance,
    )


@router.get(
    "/packages",
    response_model=List[CreditPackageResponse],
    status_code=status.HTTP_200_OK,
)
def list_packages(
    _user: AuthenticatedUser = Depends(get_current_user),
    service: BillingService = Depends(get_billing_service),
) -> List[CreditPackageResponse]:
    packages = service.list_packages()
    return [
        CreditPackageResponse(
            id=pkg.id,
            nome=pkg.nome,
            quantidade_creditos=pkg.quantidade_creditos,
            valor_por_credito=float(pkg.valor_unitario),
            valor_unitario=float(pkg.valor_unitario),
            valor_total=float(pkg.valor_total),
            descricao_beneficios=pkg.descricao_beneficios,
        )
        for pkg in packages
    ]


@router.post(
    "/orders",
    response_model=PaymentOrderResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_order(
    body: CreatePaymentOrderRequest,
    user: AuthenticatedUser = Depends(require_org_roles("ORG_ADMIN")),
    service: BillingService = Depends(get_billing_service),
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
) -> PaymentOrderResponse:
    org_id = _require_org_id(user)
    try:
        view = service.create_order(
            org_id=org_id,
            actor_user_id=user.id,
            cmd=CreateOrderCommand(**body.model_dump()),
            idempotency_key=idempotency_key,
        )
    except BillingGatewayDisabledError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    except (InvalidBillingDataError, UnsupportedPaymentMethodError) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except (PackageNotFoundError, OrganizationNotFoundError) as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except PaymentGatewayError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc

    return _to_order_response(view)


@router.get(
    "/orders/{order_id}",
    response_model=PaymentOrderResponse,
    status_code=status.HTTP_200_OK,
)
def get_order_status(
    order_id: str,
    user: AuthenticatedUser = Depends(require_org_roles("ORG_ADMIN")),
    service: BillingService = Depends(get_billing_service),
) -> PaymentOrderResponse:
    org_id = _require_org_id(user)
    try:
        view = service.get_order(org_id=org_id, order_id=order_id)
    except OrderNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return _to_order_response(view)


@router.post(
    "/webhooks/payment",
    response_model=PaymentWebhookResponse,
    status_code=status.HTTP_200_OK,
)
async def payment_webhook(
    request: Request,
    service: BillingService = Depends(get_billing_service),
    x_webhook_signature: Optional[str] = Header(default=None, alias="X-Webhook-Signature"),
    x_signature: Optional[str] = Header(default=None, alias="X-Signature"),
) -> PaymentWebhookResponse:
    raw_body = await request.body()
    signature = x_webhook_signature or x_signature

    try:
        payload = json.loads(raw_body.decode("utf-8")) if raw_body else {}
        if not isinstance(payload, dict):
            raise ValueError("Payload JSON deve ser um objeto.")
    except (UnicodeDecodeError, ValueError) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "JSON de webhook inválido.") from exc

    try:
        result = service.process_payment_webhook(
            raw_body=raw_body,
            signature_header=signature,
            payload=payload,
            correlation_id=get_correlation_id(),
        )
    except InvalidWebhookSignatureError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    except InvalidBillingDataError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except (OrderNotFoundError, PackageNotFoundError) as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc

    return PaymentWebhookResponse(
        order_id=result.order_id,
        external_payment_id=result.external_payment_id,
        status=result.status,
        credits_added=result.credits_added,
        new_balance=result.new_balance,
        already_processed=result.already_processed,
    )


@router.post(
    "/allocations",
    response_model=ContractualAllocationResponse,
    status_code=status.HTTP_201_CREATED,
)
def allocate_contractual_credits(
    body: ContractualAllocationRequest,
    user: AuthenticatedUser = Depends(require_org_roles("ORG_ADMIN")),
    service: BillingService = Depends(get_billing_service),
) -> ContractualAllocationResponse:
    """Alocação contratual de créditos quando BILLING_GATEWAY_ENABLED=false (On-Premises)."""
    org_id = _require_org_id(user)
    try:
        result = service.allocate_contractual_credits(
            org_id=org_id,
            actor_user_id=user.id,
            amount=body.credits,
            reference_id=body.reference_id,
        )
    except BillingGatewayDisabledError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    except (InvalidCreditAmountError, UnsupportedPaymentMethodError) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except OrganizationNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc

    return ContractualAllocationResponse(
        organization_id=result.organization_id,
        credits_added=result.credits_added,
        new_balance=result.new_balance,
        reference_id=result.reference_id,
    )

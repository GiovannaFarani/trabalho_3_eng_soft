"""Testes de Compra de Créditos, Gateways (OCP/DIP), Webhook HMAC-SHA256 (ADR-008), Idempotência e Modo On-Premises (REQ 05, 06, 07, ADR-015, ADR-019)."""
from decimal import Decimal
import hashlib
import hmac
import json

from fastapi.testclient import TestClient
import httpx
import pytest

from app.dependencies import get_billing_service
from app.main import create_app
from app.payments.gateway import (
    ContractualNoOpGateway,
    IPaymentGateway,
    MercadoPagoGateway,
    PaymentChargeRequest,
    PaymentChargeResult,
    VeridtPixGateway,
)
from app.repositories.user_repository import NewUser
from app.security import auth
from app.security.jwt_issuer import JwtTokenIssuer
from app.services.billing_service import BillingService, CreateOrderCommand
from tests.fakes import (
    FakeBillingRepository,
    FakeBlacklist,
    FakeOrganizationRepository,
    FakePublisher,
    FakeUserRepository,
    FakeWalletRepository,
    fake_transaction,
)

SECRET = "segredo-de-teste-com-mais-de-32-caracteres!!"
WEBHOOK_SECRET = "segredo-hmac-webhook-veridt-2026"

VALID_ORDER_PAYLOAD = {
    "package_id": "MEDIO",
    "payment_method": "VERIDT_PIX",
    "nome_completo": "Dr. Fulano da Silva",
    "email": "fulano@exemplo.com.br",
    "telefone": "(71) 99999-8888",
    "cpf": "123.456.789-09",
    "cep": "40170-110",
    "endereco": "Av. Adhemar de Barros",
    "numero": "100",
    "complemento": "Sala 302",
    "bairro": "Ondina",
    "cidade": "Salvador",
    "estado": "BA",
}


def _sign(body_bytes: bytes, secret: str = WEBHOOK_SECRET) -> str:
    return hmac.new(secret.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()


def _build_env(billing_gateway_enabled: bool = True, extra_gateways=None):
    users = FakeUserRepository()
    orgs = FakeOrganizationRepository(users)
    wallets = FakeWalletRepository()
    billing_repo = FakeBillingRepository()
    publisher = FakePublisher()
    blacklist = FakeBlacklist()
    issuer = JwtTokenIssuer(SECRET, "HS256", 60)

    admin = users.create(
        None,
        NewUser("Dr. Fulano da Silva", "fulano@exemplo.com.br", "h:Senha@123", "123.456.789-09", "ADVOGADO", "45.678/BA", True),
    )
    viewer = users.create(
        None,
        NewUser("Ana Auditora", "auditor@exemplo.com.br", "h:Senha@123", "444.555.666-77", "USUARIO_COMUM", None, True),
    )
    org = orgs.create_organization(None, "Escritório Silva & Associados", "ESCRITORIO", "SHARED_POOL")
    orgs.add_member(None, org.id, admin.id, "ORG_ADMIN")
    orgs.add_member(None, org.id, viewer.id, "VIEWER")
    wallets.create_wallet(None, org.id, initial_balance=2)

    gateways = {
        "PIX_VERIDT": VeridtPixGateway(pix_key="pix@veridt.com.br"),
        "MERCADO_PAGO": MercadoPagoGateway(),
        "CONTRATO": ContractualNoOpGateway(),
    }
    if extra_gateways:
        gateways.update(extra_gateways)

    billing_svc = BillingService(
        billing=billing_repo,
        wallets=wallets,
        organizations=orgs,
        gateways=gateways,
        publisher=publisher,
        transaction=fake_transaction,
        tenant_transaction=wallets.locked_tenant_transaction,
        webhook_secret=WEBHOOK_SECRET,
        billing_gateway_enabled=billing_gateway_enabled,
        events_queue="veridt_events_queue",
    )

    verifier = auth.TokenVerifier(SECRET, "HS256", blacklist)
    app = create_app()
    app.dependency_overrides[get_billing_service] = lambda: billing_svc
    app.dependency_overrides[auth.get_token_verifier] = lambda: verifier

    admin_token = issuer.issue(
        admin.id, admin.nome_completo, admin.email, admin.tipo_perfil, admin.numero_oab,
        org_id=org.id, org_name=org.nome, org_role="ORG_ADMIN", tenant_mode="SHARED_POOL",
    )
    viewer_token = issuer.issue(
        viewer.id, viewer.nome_completo, viewer.email, viewer.tipo_perfil, viewer.numero_oab,
        org_id=org.id, org_name=org.nome, org_role="VIEWER", tenant_mode="SHARED_POOL",
    )
    return {
        "client": TestClient(app),
        "service": billing_svc,
        "wallets": wallets,
        "billing_repo": billing_repo,
        "publisher": publisher,
        "org": org,
        "admin": admin,
        "admin_headers": {"Authorization": f"Bearer {admin_token}"},
        "viewer_headers": {"Authorization": f"Bearer {viewer_token}"},
    }


# ----------------------------------------------------------- REQ 05: Pacotes (D2)
def test_list_packages_returns_basico_medio_premium():
    env = _build_env()
    r = env["client"].get("/api/billing/packages", headers=env["admin_headers"])
    assert r.status_code == 200
    pkgs = r.json()
    assert [p["id"] for p in pkgs] == ["BASICO", "MEDIO", "PREMIUM"]
    assert [p["quantidade_creditos"] for p in pkgs] == [5, 15, 50]
    assert pkgs[0]["valor_por_credito"] == 19.90
    assert pkgs[1]["valor_total"] == 253.50


# ----------------------------------------------------------- REQ 05/06: Pedidos PIX & MP
def test_create_pix_order_generates_emv_copy_paste_and_png_qr_base64():
    env = _build_env()
    r = env["client"].post(
        "/api/billing/orders",
        json=VALID_ORDER_PAYLOAD,
        headers=env["admin_headers"],
    )
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "PENDING"
    assert body["payment_method"] == "VERIDT_PIX"
    assert body["credits"] == 15
    assert body["amount_brl"] == 253.50
    assert body["pix_copy_paste"].startswith("000201")
    assert "br.gov.bcb.pix" in body["pix_copy_paste"]
    assert body["pix_qr_code_base64"].startswith("data:image/png;base64,")
    assert body["mercado_pago_url"] is None


def test_create_mercado_pago_order_returns_checkout_url():
    env = _build_env()
    r = env["client"].post(
        "/api/billing/orders",
        json={**VALID_ORDER_PAYLOAD, "package_id": "basico", "payment_method": "MERCADO_PAGO"},
        headers=env["admin_headers"],
    )
    assert r.status_code == 201
    body = r.json()
    assert body["payment_method"] == "MERCADO_PAGO"
    assert body["credits"] == 5
    assert body["mercado_pago_url"].startswith("https://")
    assert body["pix_copy_paste"] is None


def test_mercado_pago_gateway_uses_httpx_when_access_token_is_set():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("Authorization")
        return httpx.Response(
            201,
            json={"sandbox_init_point": "https://sandbox.mercadopago.com.br/checkout/real-pref"},
        )

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as http_client:
        gw = MercadoPagoGateway(access_token="TEST-TOKEN-123", http_client=http_client)
        result = gw.create_charge(
            PaymentChargeRequest(
                order_reference="ord-mp-1",
                organization_id="org-1",
                package_id="BASICO",
                package_name="Pacote Básico",
                credits=5,
                amount_brl=Decimal("99.50"),
                payer_name="Dr. Fulano",
                payer_email="fulano@exemplo.com.br",
                payer_document="123.456.789-09",
            )
        )
    assert captured["url"] == "https://api.mercadopago.com/checkout/preferences"
    assert captured["auth"] == "Bearer TEST-TOKEN-123"
    assert result.mercado_pago_url == "https://sandbox.mercadopago.com.br/checkout/real-pref"


def test_create_order_validates_apendice_a_and_blocks_non_admin():
    env = _build_env()
    # VIEWER recebe 403
    assert env["client"].post(
        "/api/billing/orders", json=VALID_ORDER_PAYLOAD, headers=env["viewer_headers"]
    ).status_code == 403

    # CPF/CNPJ inválido -> 400
    bad_doc = env["client"].post(
        "/api/billing/orders",
        json={**VALID_ORDER_PAYLOAD, "cpf": "12345"},
        headers=env["admin_headers"],
    )
    assert bad_doc.status_code == 400

    # CEP inválido -> 400
    bad_cep = env["client"].post(
        "/api/billing/orders",
        json={**VALID_ORDER_PAYLOAD, "cep": "123"},
        headers=env["admin_headers"],
    )
    assert bad_cep.status_code == 400

    # CNPJ corporativo (14 dígitos) é aceito (ADR-015)
    cnpj_ok = env["client"].post(
        "/api/billing/orders",
        json={**VALID_ORDER_PAYLOAD, "cpf": "12.345.678/0001-90", "cnpj": "12.345.678/0001-90"},
        headers=env["admin_headers"],
    )
    assert cnpj_ok.status_code == 201


# ------------------------------------------- ADR-008 + REQ 06/07: Webhook HMAC & Idempotência
def test_webhook_rejects_missing_or_invalid_hmac_signature():
    env = _build_env()
    order_id = env["client"].post(
        "/api/billing/orders", json=VALID_ORDER_PAYLOAD, headers=env["admin_headers"]
    ).json()["order_id"]

    payload_bytes = json.dumps(
        {"order_id": order_id, "external_payment_id": "pix-tx-001", "status": "PAID"}
    ).encode("utf-8")

    # Sem assinatura -> 401
    r1 = env["client"].post(
        "/api/billing/webhooks/payment",
        content=payload_bytes,
        headers={"Content-Type": "application/json"},
    )
    assert r1.status_code == 401

    # Assinatura inválida -> 401
    r2 = env["client"].post(
        "/api/billing/webhooks/payment",
        content=payload_bytes,
        headers={"Content-Type": "application/json", "X-Webhook-Signature": "assinatura-falsa"},
    )
    assert r2.status_code == 401
    # Saldo inalterado
    assert env["wallets"].wallets[env["org"].id] == 2


def test_webhook_valid_hmac_credits_wallet_idempotently_and_publishes_req07_event():
    env = _build_env()
    order_id = env["client"].post(
        "/api/billing/orders", json=VALID_ORDER_PAYLOAD, headers=env["admin_headers"]
    ).json()["order_id"]

    payload_bytes = json.dumps(
        {"order_id": order_id, "external_payment_id": "pix-tx-999", "status": "PAID"}
    ).encode("utf-8")
    sig = f"sha256={_sign(payload_bytes)}"

    r = env["client"].post(
        "/api/billing/webhooks/payment",
        content=payload_bytes,
        headers={
            "Content-Type": "application/json",
            "X-Webhook-Signature": sig,
            "X-Correlation-ID": "corr-wh-01",
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "PAID"
    assert body["credits_added"] == 15
    assert body["new_balance"] == 17  # 2 iniciais + 15 do pacote Médio
    assert body["already_processed"] is False

    # Evento credit_purchase_confirmed publicado no RabbitMQ (REQ 07)
    assert len(env["publisher"].messages) == 1
    msg = env["publisher"].messages[0]
    assert msg["queue"] == "veridt_events_queue"
    assert msg["correlation_id"] == "corr-wh-01"
    assert msg["payload"]["eventType"] == "credit_purchase_confirmed"
    assert msg["payload"]["creditsAdded"] == 15
    assert msg["payload"]["newBalance"] == 17
    assert msg["payload"]["email"] == "fulano@exemplo.com.br"
    assert msg["payload"]["organizationId"] == env["org"].id

    # Polling GET /api/billing/orders/{order_id} já retorna PAID + novo saldo
    poll = env["client"].get(f"/api/billing/orders/{order_id}", headers=env["admin_headers"])
    assert poll.status_code == 200
    assert poll.json()["status"] == "PAID"
    assert poll.json()["credit_balance"] == 17

    # Reenvio duplicado do mesmo webhook NÃO duplica créditos nem dispara segundo e-mail!
    replay = env["client"].post(
        "/api/billing/webhooks/payment",
        content=payload_bytes,
        headers={"Content-Type": "application/json", "X-Webhook-Signature": sig},
    )
    assert replay.status_code == 200
    assert replay.json()["already_processed"] is True
    assert replay.json()["credits_added"] == 0
    assert replay.json()["new_balance"] == 17
    assert env["wallets"].wallets[env["org"].id] == 17
    assert len(env["publisher"].messages) == 1


# ------------------------------------------- ADR-015/019: Feature Flag On-Premises
def test_on_premises_flag_disables_pix_checkout_and_enables_contractual_allocation():
    env = _build_env(billing_gateway_enabled=False)

    # Checkout PIX bloqueado com 403 quando BILLING_GATEWAY_ENABLED=false
    blocked = env["client"].post(
        "/api/billing/orders", json=VALID_ORDER_PAYLOAD, headers=env["admin_headers"]
    )
    assert blocked.status_code == 403
    assert "On-Premises" in blocked.json()["detail"]

    # Alocação contratual liberada para ORG_ADMIN
    alloc = env["client"].post(
        "/api/billing/allocations",
        json={"credits": 100, "reference_id": "CONTRATO-TJBA-2026"},
        headers=env["admin_headers"],
    )
    assert alloc.status_code == 201
    assert alloc.json()["credits_added"] == 100
    assert alloc.json()["new_balance"] == 102
    assert env["wallets"].ledger[-1].tipo == "CONTRATO"
    assert env["wallets"].ledger[-1].reference_id == "CONTRATO-TJBA-2026"


# ------------------------------------------- SOLID (OCP/DIP): Gateway intercambiável
def test_ocp_custom_payment_gateway_can_be_injected_without_modifying_billing_service():
    class FakeCustomGateway(IPaymentGateway):
        @property
        def method_code(self) -> str:
            return "PIX_VERIDT"

        def create_charge(self, request: PaymentChargeRequest) -> PaymentChargeResult:
            return PaymentChargeResult(
                metodo_pagamento_db="PIX_VERIDT",
                status_db="PENDENTE",
                pix_copy_paste="CUSTOM-EMV-PAYLOAD",
                pix_qr_code_base64="data:image/png;base64,AAAA",
            )

    env = _build_env(extra_gateways={"PIX_VERIDT": FakeCustomGateway()})
    view = env["service"].create_order(
        org_id=env["org"].id,
        actor_user_id=env["admin"].id,
        cmd=CreateOrderCommand(**VALID_ORDER_PAYLOAD),
    )
    assert view.pix_copy_paste == "CUSTOM-EMV-PAYLOAD"
    assert view.pix_qr_code_base64 == "data:image/png;base64,AAAA"

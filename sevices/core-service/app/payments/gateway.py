"""Gateways de Pagamento (REQ 05, REQ 06, ADR-015, ADR-019).

Princípios SOLID (Pessoa 1 - OCP e DIP):
  - DIP: BillingService depende apenas da abstração `IPaymentGateway`, nunca de
    `qrcode`, `httpx` ou APIs concretas de pagamento.
  - OCP: novos meios de pagamento (ex.: Boleto, Stripe) podem ser adicionados
    implementando `IPaymentGateway` e registrando no dicionário de gateways em
    `app/dependencies.py`, sem alterar nenhuma linha do `BillingService`.

Implementações intercambiáveis:
  - VeridtPixGateway      -> gera código EMV PIX (BR Code + CRC16) e QR Code PNG Base64
  - MercadoPagoGateway    -> cria preferência via HTTPX (sandbox/produção) ou simulador local
  - ContractualNoOpGateway -> alocação contratual para implantações On-Premises (ADR-015/019)
"""
import base64
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import io
from typing import Optional
import uuid

import httpx
import qrcode

from app.domain.errors import PaymentGatewayError


@dataclass(frozen=True)
class PaymentChargeRequest:
    order_reference: str
    organization_id: str
    package_id: str
    package_name: str
    credits: int
    amount_brl: Decimal
    payer_name: str
    payer_email: str
    payer_document: str


@dataclass(frozen=True)
class PaymentChargeResult:
    metodo_pagamento_db: str  # 'PIX_VERIDT' | 'MERCADO_PAGO' | 'CONTRATO'
    status_db: str  # 'PENDENTE' | 'PAGO'
    pix_copy_paste: Optional[str] = None
    pix_qr_code_base64: Optional[str] = None
    mercado_pago_url: Optional[str] = None
    expires_at: Optional[datetime] = None


class IPaymentGateway(ABC):
    """Contrato abstrato de gateway de pagamento (OCP / DIP)."""

    @property
    @abstractmethod
    def method_code(self) -> str:
        """Código interno persistido no banco ('PIX_VERIDT', 'MERCADO_PAGO', 'CONTRATO')."""

    @abstractmethod
    def create_charge(self, request: PaymentChargeRequest) -> PaymentChargeResult:
        """Cria a cobrança ou intenção de pagamento no gateway selecionado."""


def _emv_tlv(field_id: str, value: str) -> str:
    return f"{field_id}{len(value):02d}{value}"


def _crc16_ccitt(payload: str) -> str:
    crc = 0xFFFF
    for byte in payload.encode("utf-8"):
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return f"{crc:04X}"


def build_pix_emv_payload(
    pix_key: str,
    amount_brl: Decimal,
    txid: str,
    merchant_name: str = "VERIDT PROVAS DIGITAIS",
    merchant_city: str = "SALVADOR",
) -> str:
    """Monta payload EMV/BR Code padrão BACEN (Copia e Cola) com CRC16-CCITT."""
    safe_name = merchant_name[:25].upper()
    safe_city = merchant_city[:15].upper()
    safe_txid = "".join(ch for ch in txid if ch.isalnum())[:25] or "VERIDT001"
    merchant_account = _emv_tlv("00", "br.gov.bcb.pix") + _emv_tlv("01", pix_key)
    additional_data = _emv_tlv("05", safe_txid)
    amount_str = f"{amount_brl:.2f}"

    without_crc = (
        _emv_tlv("00", "01")
        + _emv_tlv("26", merchant_account)
        + _emv_tlv("52", "0000")
        + _emv_tlv("53", "986")
        + _emv_tlv("54", amount_str)
        + _emv_tlv("58", "BR")
        + _emv_tlv("59", safe_name)
        + _emv_tlv("60", safe_city)
        + _emv_tlv("62", additional_data)
        + "6304"
    )
    return without_crc + _crc16_ccitt(without_crc)


def _generate_qr_base64_png(data: str) -> str:
    qr = qrcode.QRCode(version=None, box_size=8, border=2)
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


class VeridtPixGateway(IPaymentGateway):
    """Gateway PIX nativo da plataforma Veridt (EMV Copia e Cola + QR Code Base64)."""

    def __init__(
        self,
        pix_key: str = "pix@veridt.com.br",
        merchant_name: str = "VERIDT PROVAS DIGITAIS",
        merchant_city: str = "SALVADOR",
        ttl_minutes: int = 30,
    ) -> None:
        self._pix_key = pix_key
        self._merchant_name = merchant_name
        self._merchant_city = merchant_city
        self._ttl_minutes = ttl_minutes

    @property
    def method_code(self) -> str:
        return "PIX_VERIDT"

    def create_charge(self, request: PaymentChargeRequest) -> PaymentChargeResult:
        emv = build_pix_emv_payload(
            pix_key=self._pix_key,
            amount_brl=request.amount_brl,
            txid=request.order_reference,
            merchant_name=self._merchant_name,
            merchant_city=self._merchant_city,
        )
        qr_data_uri = _generate_qr_base64_png(emv)
        expires_at = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(
            minutes=self._ttl_minutes
        )
        return PaymentChargeResult(
            metodo_pagamento_db=self.method_code,
            status_db="PENDENTE",
            pix_copy_paste=emv,
            pix_qr_code_base64=qr_data_uri,
            mercado_pago_url=None,
            expires_at=expires_at,
        )


class MercadoPagoGateway(IPaymentGateway):
    """Gateway Mercado Pago (API Checkout Pro sandbox via httpx ou simulador local)."""

    def __init__(
        self,
        access_token: Optional[str] = None,
        api_base_url: str = "https://api.mercadopago.com",
        frontend_base_url: str = "http://localhost:5173",
        timeout_seconds: float = 10.0,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        self._access_token = (access_token or "").strip() or None
        self._api_base_url = api_base_url.rstrip("/")
        self._frontend_base_url = frontend_base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._http_client = http_client

    @property
    def method_code(self) -> str:
        return "MERCADO_PAGO"

    def create_charge(self, request: PaymentChargeRequest) -> PaymentChargeResult:
        expires_at = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=24)

        if not self._access_token:
            # Modo simulador local determinístico para ambiente offline/demonstração
            pref_id = f"veridt-{uuid.uuid5(uuid.NAMESPACE_URL, request.order_reference).hex[:16]}"
            checkout_url = (
                f"https://sandbox.mercadopago.com.br/checkout/v1/redirect?pref_id={pref_id}"
            )
            return PaymentChargeResult(
                metodo_pagamento_db=self.method_code,
                status_db="PENDENTE",
                mercado_pago_url=checkout_url,
                expires_at=expires_at,
            )

        payload = {
            "external_reference": request.order_reference,
            "items": [
                {
                    "id": request.package_id,
                    "title": f"Veridt - {request.package_name} ({request.credits} créditos)",
                    "quantity": 1,
                    "currency_id": "BRL",
                    "unit_price": float(request.amount_brl),
                }
            ],
            "payer": {
                "name": request.payer_name,
                "email": request.payer_email,
            },
            "back_urls": {
                "success": f"{self._frontend_base_url}/billing?status=approved",
                "pending": f"{self._frontend_base_url}/billing?status=pending",
                "failure": f"{self._frontend_base_url}/billing?status=failure",
            },
        }
        headers = {
            "Authorization": f"Bearer {self._access_token}",
            "Content-Type": "application/json",
            "X-Idempotency-Key": request.order_reference,
        }

        try:
            if self._http_client is not None:
                response = self._http_client.post(
                    f"{self._api_base_url}/checkout/preferences",
                    json=payload,
                    headers=headers,
                )
            else:
                with httpx.Client(timeout=self._timeout) as client:
                    response = client.post(
                        f"{self._api_base_url}/checkout/preferences",
                        json=payload,
                        headers=headers,
                    )
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise PaymentGatewayError(
                f"Falha ao criar preferência no Mercado Pago: {exc}"
            ) from exc

        checkout_url = data.get("sandbox_init_point") or data.get("init_point")
        if not checkout_url:
            raise PaymentGatewayError("Mercado Pago não retornou URL de checkout.")

        return PaymentChargeResult(
            metodo_pagamento_db=self.method_code,
            status_db="PENDENTE",
            mercado_pago_url=checkout_url,
            expires_at=expires_at,
        )


class ContractualNoOpGateway(IPaymentGateway):
    """Gateway contratual (No-Op) para implantações On-Premises / Órgãos Públicos (ADR-015/019)."""

    @property
    def method_code(self) -> str:
        return "CONTRATO"

    def create_charge(self, request: PaymentChargeRequest) -> PaymentChargeResult:
        return PaymentChargeResult(
            metodo_pagamento_db=self.method_code,
            status_db="PAGO",
            pix_copy_paste=None,
            pix_qr_code_base64=None,
            mercado_pago_url=None,
            expires_at=None,
        )

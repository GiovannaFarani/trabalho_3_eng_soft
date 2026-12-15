"""Contratos HTTP (corpo das requisições e respostas) do core-service."""
from typing import Literal, Optional

from pydantic import BaseModel, EmailStr, Field


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=1, max_length=200)
    # bcrypt só usa os primeiros 72 bytes: limitamos para evitar senhas truncadas.
    nova_senha: str = Field(min_length=1, max_length=72)


class MessageResponse(BaseModel):
    message: str


# ------------------------------------------------- Cadastro / Login / Logout
# Campos do Apêndice A / Tela 1 (REQ 01, Decisão D1) e do REQ 03.
class RegisterRequest(BaseModel):
    nome_completo: str = Field(min_length=3, max_length=150)
    email: EmailStr = Field(max_length=150)
    senha: str = Field(min_length=1, max_length=72)
    cpf: str = Field(min_length=11, max_length=14)
    tipo_perfil: Literal["ADVOGADO", "USUARIO_COMUM"]
    numero_oab: Optional[str] = Field(default=None, max_length=30)
    # Sem default True: o aceite precisa vir explícito do usuário (LGPD).
    termos_aceitos: bool = False


class LoginRequest(BaseModel):
    email: EmailStr
    senha: str = Field(min_length=1, max_length=200)


class UserResponse(BaseModel):
    id: str
    nome_completo: str
    email: str
    cpf: str
    tipo_perfil: str
    numero_oab: Optional[str]
    org_id: Optional[str] = None
    org_name: Optional[str] = None
    org_role: Optional[str] = None
    tenant_mode: Optional[str] = None
    credit_balance: Optional[int] = None


class LoginResponse(BaseModel):
    token: str
    token_type: str = "Bearer"
    user: UserResponse


# ------------------------------------------- Organizações & Membros (NR1)
OrgRoleLiteral = Literal["ORG_ADMIN", "RECORDER", "VIEWER"]
TenantModeLiteral = Literal["SHARED_POOL", "DEDICATED_SILO"]


class CreateOrganizationRequest(BaseModel):
    nome: str = Field(min_length=2, max_length=150)
    tipo: Optional[str] = Field(default=None, max_length=30)
    tenant_mode: TenantModeLiteral = "SHARED_POOL"


class OrganizationResponse(BaseModel):
    id: str
    nome: str
    tipo: str
    tenant_mode: str
    credit_balance: int = 0


class OrganizationMemberResponse(BaseModel):
    user_id: str
    nome_completo: str
    email: str
    tipo_perfil: str
    numero_oab: Optional[str] = None
    org_role: str
    joined_at: Optional[str] = None


class InviteMemberRequest(BaseModel):
    email: EmailStr
    org_role: OrgRoleLiteral


class UpdateMemberRoleRequest(BaseModel):
    org_role: OrgRoleLiteral


# ------------------------------------------- Carteira Compartilhada (NR2)
class WalletSummaryResponse(BaseModel):
    organization_id: str
    saldo: int
    credit_balance: int


class CreditLedgerEntryResponse(BaseModel):
    id: str
    operation: str
    tipo: str
    amount: int
    quantidade: int
    balance_after: Optional[int] = None
    actor_user_id: str
    actor_name: str
    actor_email: Optional[str] = None
    reference_id: Optional[str] = None
    record_id: Optional[str] = None
    order_id: Optional[str] = None
    reason: str
    descricao: str
    created_at: str


class ReserveCreditRequest(BaseModel):
    record_id: str = Field(min_length=1, max_length=100)
    amount: int = Field(default=1, ge=1)


class RefundCreditRequest(BaseModel):
    record_id: str = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=1, max_length=300)
    amount: int = Field(default=1, ge=1)


class WalletOperationResponse(BaseModel):
    organization_id: str
    saldo: int
    credit_balance: int
    delta: int
    tipo: str
    reference_id: Optional[str] = None
    already_applied: bool = False


# ------------------------------------- Compra de Créditos & Pagamento (REQ 05-07)
class CreditPackageResponse(BaseModel):
    id: str
    nome: str
    quantidade_creditos: int
    valor_por_credito: float
    valor_unitario: float
    valor_total: float
    descricao_beneficios: str


class CreatePaymentOrderRequest(BaseModel):
    package_id: str = Field(min_length=1, max_length=30)
    payment_method: str = Field(min_length=1, max_length=30)
    # Campos de faturamento (Apêndice A)
    nome_completo: str = Field(min_length=1, max_length=150)
    email: EmailStr = Field(max_length=150)
    telefone: str = Field(min_length=1, max_length=30)
    cpf: str = Field(min_length=1, max_length=20)
    cnpj: Optional[str] = Field(default=None, max_length=20)
    cep: str = Field(min_length=1, max_length=15)
    endereco: str = Field(min_length=1, max_length=200)
    numero: str = Field(min_length=1, max_length=20)
    complemento: str = Field(default="", max_length=100)
    bairro: str = Field(min_length=1, max_length=100)
    cidade: str = Field(min_length=1, max_length=100)
    estado: str = Field(min_length=2, max_length=50)


class PaymentOrderResponse(BaseModel):
    order_id: str
    id: str
    status: str
    payment_method: str
    amount_brl: float
    credits: int
    pix_copy_paste: Optional[str] = None
    pix_qr_code_base64: Optional[str] = None
    mercado_pago_url: Optional[str] = None
    expires_at: Optional[str] = None
    credit_balance: Optional[int] = None


class PaymentWebhookResponse(BaseModel):
    order_id: str
    external_payment_id: str
    status: str
    credits_added: int
    new_balance: int
    already_processed: bool = False


class ContractualAllocationRequest(BaseModel):
    credits: int = Field(ge=1)
    reference_id: Optional[str] = Field(default=None, max_length=100)


class ContractualAllocationResponse(BaseModel):
    organization_id: str
    credits_added: int
    new_balance: int
    reference_id: str

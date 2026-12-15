"""OrganizationController (NR1 / NR2) - camada HTTP do SRP.

Traduz requisições HTTP <-> OrganizationService / WalletService e erros de
domínio -> status codes HTTP. Apenas ORG_ADMIN pode executar mutações em membros.
"""
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.dependencies import get_organization_service, get_wallet_service
from app.domain.errors import (
    InsufficientCreditsError,
    InvalidCreditAmountError,
    InvalidOrgRoleError,
    InvalidTenantModeError,
    LastOrgAdminError,
    MemberAlreadyExistsError,
    MemberNotFoundError,
    OrganizationNotFoundError,
    UserNotFoundError,
    WalletNotFoundError,
)
from app.logging_config import get_correlation_id
from app.schemas import (
    CreateOrganizationRequest,
    CreditLedgerEntryResponse,
    InviteMemberRequest,
    OrganizationMemberResponse,
    OrganizationResponse,
    RefundCreditRequest,
    ReserveCreditRequest,
    UpdateMemberRoleRequest,
    WalletOperationResponse,
    WalletSummaryResponse,
)
from app.security.auth import AuthenticatedUser, get_current_user, require_org_roles
from app.services.organization_service import OrganizationService
from app.services.wallet_service import WalletService

router = APIRouter(prefix="/api/organizations", tags=["Organizações & Carteira (NR1, NR2)"])


def _require_org_id(user: AuthenticatedUser) -> str:
    if not user.org_id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Token sem contexto organizacional (org_id).",
        )
    return user.org_id


def _to_member_response(member) -> OrganizationMemberResponse:
    return OrganizationMemberResponse(
        user_id=member.user_id,
        nome_completo=member.nome_completo,
        email=member.email,
        tipo_perfil=member.tipo_perfil,
        numero_oab=member.numero_oab,
        org_role=member.org_role,
        joined_at=member.joined_at.isoformat() if member.joined_at else None,
    )


@router.post("", response_model=OrganizationResponse, status_code=status.HTTP_201_CREATED)
def create_organization(
    body: CreateOrganizationRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    service: OrganizationService = Depends(get_organization_service),
) -> OrganizationResponse:
    try:
        summary = service.create_organization(
            actor_user_id=user.id,
            nome=body.nome,
            tipo=body.tipo,
            tenant_mode=body.tenant_mode,
        )
    except (InvalidTenantModeError, ValueError) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    org = summary.organization
    return OrganizationResponse(
        id=org.id,
        nome=org.nome,
        tipo=org.tipo,
        tenant_mode=org.tenancy_mode,
        credit_balance=summary.credit_balance,
    )


@router.get(
    "/current/members",
    response_model=List[OrganizationMemberResponse],
    status_code=status.HTTP_200_OK,
)
def list_members(
    user: AuthenticatedUser = Depends(get_current_user),
    service: OrganizationService = Depends(get_organization_service),
) -> List[OrganizationMemberResponse]:
    org_id = _require_org_id(user)
    try:
        members = service.list_members(org_id)
    except OrganizationNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return [_to_member_response(m) for m in members]


@router.post(
    "/current/members",
    response_model=OrganizationMemberResponse,
    status_code=status.HTTP_201_CREATED,
)
def invite_member(
    body: InviteMemberRequest,
    user: AuthenticatedUser = Depends(require_org_roles("ORG_ADMIN")),
    service: OrganizationService = Depends(get_organization_service),
) -> OrganizationMemberResponse:
    org_id = _require_org_id(user)
    try:
        member = service.invite_member(
            org_id=org_id,
            actor_user_id=user.id,
            email=body.email,
            org_role=body.org_role,
            correlation_id=get_correlation_id(),
        )
    except InvalidOrgRoleError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except (OrganizationNotFoundError, UserNotFoundError) as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except MemberAlreadyExistsError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return _to_member_response(member)


@router.patch(
    "/current/members/{user_id}",
    response_model=OrganizationMemberResponse,
    status_code=status.HTTP_200_OK,
)
def update_member_role(
    user_id: str,
    body: UpdateMemberRoleRequest,
    user: AuthenticatedUser = Depends(require_org_roles("ORG_ADMIN")),
    service: OrganizationService = Depends(get_organization_service),
) -> OrganizationMemberResponse:
    org_id = _require_org_id(user)
    try:
        updated = service.update_member_role(
            org_id=org_id,
            actor_user_id=user.id,
            target_user_id=user_id,
            new_role=body.org_role,
        )
    except (InvalidOrgRoleError, LastOrgAdminError) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except MemberNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return _to_member_response(updated)


@router.delete(
    "/current/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_member(
    user_id: str,
    user: AuthenticatedUser = Depends(require_org_roles("ORG_ADMIN")),
    service: OrganizationService = Depends(get_organization_service),
) -> Response:
    org_id = _require_org_id(user)
    try:
        service.remove_member(
            org_id=org_id,
            actor_user_id=user.id,
            target_user_id=user_id,
        )
    except LastOrgAdminError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except MemberNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------- Carteira & Extrato (NR2)
@router.get(
    "/current/wallet",
    response_model=WalletSummaryResponse,
    status_code=status.HTTP_200_OK,
)
def get_wallet_summary(
    user: AuthenticatedUser = Depends(get_current_user),
    wallet_service: WalletService = Depends(get_wallet_service),
) -> WalletSummaryResponse:
    org_id = _require_org_id(user)
    try:
        balance = wallet_service.get_balance(org_id)
    except WalletNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return WalletSummaryResponse(
        organization_id=org_id,
        saldo=balance,
        credit_balance=balance,
    )


@router.get(
    "/current/ledger",
    response_model=List[CreditLedgerEntryResponse],
    status_code=status.HTTP_200_OK,
)
def list_credit_ledger(
    user: AuthenticatedUser = Depends(get_current_user),
    wallet_service: WalletService = Depends(get_wallet_service),
) -> List[CreditLedgerEntryResponse]:
    org_id = _require_org_id(user)
    entries = wallet_service.list_ledger(org_id)
    return [
        CreditLedgerEntryResponse(
            id=entry.id,
            operation=entry.operation,
            tipo=entry.tipo,
            amount=entry.amount,
            quantidade=entry.amount,
            balance_after=None,
            actor_user_id=entry.actor_user_id,
            actor_name=entry.actor_name,
            actor_email=entry.actor_email,
            reference_id=entry.reference_id,
            record_id=entry.reference_id if entry.tipo in ("CONSUMO", "ESTORNO") else None,
            order_id=entry.reference_id if entry.tipo in ("COMPRA", "CONTRATO") else None,
            reason=entry.reason,
            descricao=entry.reason,
            created_at=entry.created_at.isoformat() if entry.created_at else "",
        )
        for entry in entries
    ]


@router.post(
    "/current/wallet/reserve",
    response_model=WalletOperationResponse,
    status_code=status.HTTP_200_OK,
)
def reserve_credit(
    body: ReserveCreditRequest,
    user: AuthenticatedUser = Depends(require_org_roles("ORG_ADMIN", "RECORDER")),
    wallet_service: WalletService = Depends(get_wallet_service),
) -> WalletOperationResponse:
    org_id = _require_org_id(user)
    try:
        result = wallet_service.reserve_credit(
            org_id=org_id,
            actor_user_id=user.id,
            record_id=body.record_id,
            amount=body.amount,
        )
    except InvalidCreditAmountError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except InsufficientCreditsError as exc:
        raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED, str(exc)) from exc
    except WalletNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc

    return WalletOperationResponse(
        organization_id=result.organization_id,
        saldo=result.balance,
        credit_balance=result.balance,
        delta=result.delta,
        tipo=result.tipo,
        reference_id=result.reference_id,
        already_applied=result.already_applied,
    )


@router.post(
    "/current/wallet/refund",
    response_model=WalletOperationResponse,
    status_code=status.HTTP_200_OK,
)
def refund_credit(
    body: RefundCreditRequest,
    user: AuthenticatedUser = Depends(require_org_roles("ORG_ADMIN", "RECORDER")),
    wallet_service: WalletService = Depends(get_wallet_service),
) -> WalletOperationResponse:
    org_id = _require_org_id(user)
    try:
        result = wallet_service.refund_credit(
            org_id=org_id,
            actor_user_id=user.id,
            record_id=body.record_id,
            reason=body.reason,
            amount=body.amount,
        )
    except InvalidCreditAmountError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except WalletNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc

    return WalletOperationResponse(
        organization_id=result.organization_id,
        saldo=result.balance,
        credit_balance=result.balance,
        delta=result.delta,
        tipo=result.tipo,
        reference_id=result.reference_id,
        already_applied=result.already_applied,
    )

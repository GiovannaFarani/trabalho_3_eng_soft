"""Testes de Organizações, Membros, Revogação por Mudança de Papel e Carteira Compartilhada (NR1, NR2, ADR-003, ADR-012, ADR-018)."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import pytest

from app.dependencies import (
    get_auth_service,
    get_organization_service,
    get_wallet_service,
)
from app.domain.errors import InsufficientCreditsError
from app.main import create_app
from app.repositories.user_repository import NewUser
from app.security import auth
from app.security.jwt_issuer import JwtTokenIssuer
from app.services.auth_service import AuthService
from app.services.organization_service import OrganizationService
from app.services.wallet_service import WalletService
from tests.fakes import (
    FakeBlacklist,
    FakeHasher,
    FakeOrganizationRepository,
    FakePublisher,
    FakeRevokedTokens,
    FakeUserRepository,
    FakeWalletRepository,
    fake_transaction,
)

SECRET = "segredo-de-teste-com-mais-de-32-caracteres!!"


class _MutableClock:
    def __init__(self, initial: datetime) -> None:
        self.current = initial

    def utc_aware(self) -> datetime:
        return self.current

    def utc_naive(self) -> datetime:
        return self.current.replace(tzinfo=None)


@pytest.fixture
def env():
    clock = _MutableClock(datetime.now(timezone.utc) - timedelta(seconds=30))
    users = FakeUserRepository()
    orgs = FakeOrganizationRepository(users)
    wallets = FakeWalletRepository()
    blacklist = FakeBlacklist()
    revoked = FakeRevokedTokens(blacklist)
    publisher = FakePublisher()
    issuer = JwtTokenIssuer(SECRET, "HS256", 60, clock=clock.utc_aware)

    auth_svc = AuthService(
        users=users,
        revoked_tokens=revoked,
        hasher=FakeHasher(),
        tokens=issuer,
        transaction=fake_transaction,
        organizations=orgs,
        wallets=wallets,
        tenant_transaction=wallets.locked_tenant_transaction,
    )
    org_svc = OrganizationService(
        organizations=orgs,
        users=users,
        wallets=wallets,
        revoked_tokens=revoked,
        publisher=publisher,
        transaction=fake_transaction,
        events_queue="veridt_events_queue",
        tenant_transaction=wallets.locked_tenant_transaction,
        clock=clock.utc_naive,
    )
    wallet_svc = WalletService(
        wallets=wallets,
        users=users,
        tenant_transaction=wallets.locked_tenant_transaction,
        control_plane_transaction=fake_transaction,
    )
    verifier = auth.TokenVerifier(SECRET, "HS256", blacklist)

    app = create_app()
    app.dependency_overrides[get_auth_service] = lambda: auth_svc
    app.dependency_overrides[get_organization_service] = lambda: org_svc
    app.dependency_overrides[get_wallet_service] = lambda: wallet_svc
    app.dependency_overrides[auth.get_token_verifier] = lambda: verifier

    # Seed: admin + operador + auditor + usuário externo para convite
    admin = users.create(
        None,
        NewUser("Dr. Fulano", "admin@escritorio.com.br", "h:Senha@123", "111.111.111-11", "ADVOGADO", "12.345/BA", True),
    )
    recorder = users.create(
        None,
        NewUser("Carlos Operador", "operador@escritorio.com.br", "h:Senha@123", "222.222.222-22", "USUARIO_COMUM", None, True),
    )
    viewer = users.create(
        None,
        NewUser("Ana Auditora", "auditor@escritorio.com.br", "h:Senha@123", "333.333.333-33", "USUARIO_COMUM", None, True),
    )
    outsider = users.create(
        None,
        NewUser("João Convidado", "novo@escritorio.com.br", "h:Senha@123", "444.444.444-44", "ADVOGADO", "99.999/BA", True),
    )

    org = orgs.create_organization(None, "Escritório Silva & Associados", "ESCRITORIO", "SHARED_POOL")
    orgs.add_member(None, org.id, admin.id, "ORG_ADMIN")
    orgs.add_member(None, org.id, recorder.id, "RECORDER")
    orgs.add_member(None, org.id, viewer.id, "VIEWER")
    wallets.create_wallet(None, org.id, initial_balance=5)

    def token_for(user, role_override=None):
        member = orgs.find_member(None, org.id, user.id)
        return issuer.issue(
            user_id=user.id,
            nome=user.nome_completo,
            email=user.email,
            role=user.tipo_perfil,
            oab=user.numero_oab,
            org_id=org.id,
            org_name=org.nome,
            org_role=role_override or (member.org_role if member else "VIEWER"),
            tenant_mode=org.tenancy_mode,
        )

    return {
        "client": TestClient(app),
        "clock": clock,
        "users": users,
        "orgs": orgs,
        "wallets": wallets,
        "wallet_svc": wallet_svc,
        "publisher": publisher,
        "org": org,
        "admin": admin,
        "recorder": recorder,
        "viewer": viewer,
        "outsider": outsider,
        "token_for": token_for,
    }


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# ----------------------------------------------------------- NR1: Organizações & Membros
def test_create_organization_supports_shared_pool_and_dedicated_silo(env):
    token = env["token_for"](env["admin"])
    r1 = env["client"].post(
        "/api/organizations",
        json={"nome": "Escritório Novo", "tipo": "LAW_FIRM", "tenant_mode": "SHARED_POOL"},
        headers=_auth(token),
    )
    assert r1.status_code == 201
    assert r1.json()["tipo"] == "ESCRITORIO"
    assert r1.json()["tenant_mode"] == "SHARED_POOL"
    assert r1.json()["credit_balance"] == 0

    r2 = env["client"].post(
        "/api/organizations",
        json={"nome": "PGE Bahia", "tipo": "PUBLIC_INSTITUTION", "tenant_mode": "DEDICATED_SILO"},
        headers=_auth(token),
    )
    assert r2.status_code == 201
    assert r2.json()["tipo"] == "INSTITUICAO_PUBLICA"
    assert r2.json()["tenant_mode"] == "DEDICATED_SILO"


def test_list_members_available_for_org_members(env):
    r = env["client"].get(
        "/api/organizations/current/members",
        headers=_auth(env["token_for"](env["viewer"])),
    )
    assert r.status_code == 200
    emails = {m["email"] for m in r.json()}
    assert emails == {
        "admin@escritorio.com.br",
        "operador@escritorio.com.br",
        "auditor@escritorio.com.br",
    }


def test_invite_member_publishes_email_event_and_blocks_non_admins(env):
    # RECORDER e VIEWER recebem 403
    for non_admin in (env["recorder"], env["viewer"]):
        forbidden = env["client"].post(
            "/api/organizations/current/members",
            json={"email": "novo@escritorio.com.br", "org_role": "RECORDER"},
            headers=_auth(env["token_for"](non_admin)),
        )
        assert forbidden.status_code == 403

    # ORG_ADMIN consegue convidar e evento é publicado na fila veridt_events_queue
    r = env["client"].post(
        "/api/organizations/current/members",
        json={"email": "novo@escritorio.com.br", "org_role": "RECORDER"},
        headers={**_auth(env["token_for"](env["admin"])), "X-Correlation-ID": "corr-invite-1"},
    )
    assert r.status_code == 201
    assert r.json()["email"] == "novo@escritorio.com.br"
    assert r.json()["org_role"] == "RECORDER"

    assert len(env["publisher"].messages) == 1
    msg = env["publisher"].messages[0]
    assert msg["queue"] == "veridt_events_queue"
    assert msg["correlation_id"] == "corr-invite-1"
    assert msg["payload"]["eventType"] == "organization_member_invited"
    assert msg["payload"]["email"] == "novo@escritorio.com.br"
    assert msg["payload"]["orgRole"] == "RECORDER"

    # Convidar novamente -> 409 Conflict
    dup = env["client"].post(
        "/api/organizations/current/members",
        json={"email": "novo@escritorio.com.br", "org_role": "VIEWER"},
        headers=_auth(env["token_for"](env["admin"])),
    )
    assert dup.status_code == 409


def test_demoting_or_removing_member_immediately_revokes_active_jwt(env):
    recorder_token = env["token_for"](env["recorder"])
    # Antes do rebaixamento, token funciona normalmente
    assert env["client"].get(
        "/api/organizations/current/wallet", headers=_auth(recorder_token)
    ).status_code == 200

    # Avança o relógio 5s e rebaixa RECORDER -> VIEWER
    env["clock"].current += timedelta(seconds=5)
    r = env["client"].patch(
        f"/api/organizations/current/members/{env['recorder'].id}",
        json={"org_role": "VIEWER"},
        headers=_auth(env["token_for"](env["admin"])),
    )
    assert r.status_code == 200
    assert r.json()["org_role"] == "VIEWER"

    # Token antigo do operador é cortado IMEDIATAMENTE com 401 (revoked_before)
    revoked_resp = env["client"].get(
        "/api/organizations/current/wallet", headers=_auth(recorder_token)
    )
    assert revoked_resp.status_code == 401
    assert "Sessão encerrada" in revoked_resp.json()["detail"]

    # Um novo token emitido APÓS o revoked_before funciona normalmente
    env["clock"].current += timedelta(seconds=5)
    fresh_token = env["token_for"](env["recorder"])
    assert env["client"].get(
        "/api/organizations/current/wallet", headers=_auth(fresh_token)
    ).status_code == 200

    # Remoção também invalida o novo token imediatamente
    env["clock"].current += timedelta(seconds=5)
    del_resp = env["client"].delete(
        f"/api/organizations/current/members/{env['recorder'].id}",
        headers=_auth(env["token_for"](env["admin"])),
    )
    assert del_resp.status_code == 204
    assert env["client"].get(
        "/api/organizations/current/wallet", headers=_auth(fresh_token)
    ).status_code == 401


def test_cannot_demote_or_remove_last_org_admin(env):
    admin_headers = _auth(env["token_for"](env["admin"]))
    r_patch = env["client"].patch(
        f"/api/organizations/current/members/{env['admin'].id}",
        json={"org_role": "VIEWER"},
        headers=admin_headers,
    )
    assert r_patch.status_code == 400

    r_del = env["client"].delete(
        f"/api/organizations/current/members/{env['admin'].id}",
        headers=admin_headers,
    )
    assert r_del.status_code == 400


# ------------------------------------------- NR2: Carteira Compartilhada & Concorrência
def test_wallet_reserve_and_idempotent_refund_with_ledger(env):
    recorder_headers = _auth(env["token_for"](env["recorder"]))
    viewer_headers = _auth(env["token_for"](env["viewer"]))

    # VIEWER não pode reservar crédito
    assert env["client"].post(
        "/api/organizations/current/wallet/reserve",
        json={"record_id": "VRD-2026-9001"},
        headers=viewer_headers,
    ).status_code == 403

    # RECORDER reserva 1 crédito (saldo 5 -> 4)
    r_res = env["client"].post(
        "/api/organizations/current/wallet/reserve",
        json={"record_id": "VRD-2026-9001"},
        headers=recorder_headers,
    )
    assert r_res.status_code == 200
    assert r_res.json()["saldo"] == 4
    assert r_res.json()["delta"] == -1
    assert env["wallets"].for_update_calls >= 1

    # Estorno compensatório (saldo 4 -> 5)
    r_ref = env["client"].post(
        "/api/organizations/current/wallet/refund",
        json={"record_id": "VRD-2026-9001", "reason": "URL indisponível"},
        headers=recorder_headers,
    )
    assert r_ref.status_code == 200
    assert r_ref.json()["saldo"] == 5
    assert r_ref.json()["already_applied"] is False

    # Reenvio do mesmo estorno é idempotente (não duplica crédito!)
    r_ref_dup = env["client"].post(
        "/api/organizations/current/wallet/refund",
        json={"record_id": "VRD-2026-9001", "reason": "Retry"},
        headers=recorder_headers,
    )
    assert r_ref_dup.status_code == 200
    assert r_ref_dup.json()["saldo"] == 5
    assert r_ref_dup.json()["already_applied"] is True

    # Extrato (credit_ledger) registra CONSUMO e ESTORNO com nome do ator
    r_ledger = env["client"].get("/api/organizations/current/ledger", headers=viewer_headers)
    assert r_ledger.status_code == 200
    entries = r_ledger.json()
    assert len(entries) == 2
    assert {e["operation"] for e in entries} == {"DEBIT", "REFUND"}
    assert all(e["actor_name"] == "Carlos Operador" for e in entries)


def test_wallet_concurrent_reserves_prevent_negative_balance(env):
    """Dois membros iniciam capturas no mesmo instante com apenas 1 crédito disponível."""
    env["wallets"].wallets[env["org"].id] = 1
    wallet_svc = env["wallet_svc"]

    def attempt(idx: int):
        try:
            wallet_svc.reserve_credit(
                org_id=env["org"].id,
                actor_user_id=env["admin"].id if idx == 0 else env["recorder"].id,
                record_id=f"VRD-CONC-{idx}",
            )
            return "ok"
        except InsufficientCreditsError:
            return "insufficient"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(attempt, [0, 1]))

    assert sorted(outcomes) == ["insufficient", "ok"]
    assert env["wallets"].wallets[env["org"].id] == 0

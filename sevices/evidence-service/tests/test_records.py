from contextlib import contextmanager
from datetime import datetime
import pytest
from fastapi.testclient import TestClient

from app.database.tenant_router import ITenantConnectionRouter, TenantMetadata
from app.dependencies import get_tenant_router, get_worm_storage
from app.evidence.worm_storage import IWormStorageAdapter
from app.main import app
from app.security.auth import AuthenticatedUser, get_current_user


class FakeTenantRouter(ITenantConnectionRouter):
    def __init__(self, records_by_org: dict):
        self._records_by_org = records_by_org

    def resolve_tenant(self, organization_id: str) -> TenantMetadata:
        return TenantMetadata(
            organization_id=organization_id,
            nome="Escritório Silva & Associados",
            tenancy_mode="SHARED_POOL",
            db_connection_key="PRIMARY",
            storage_bucket="veridt-evidences",
        )

    @contextmanager
    def control_plane_transaction(self):
        class FakeCpCursor:
            def execute(self, *_args, **_kwargs):
                pass

            def fetchall(self):
                return [{"id": "u-1", "nome_completo": "Dr. Fulano da Silva"}]

            def fetchone(self):
                return {
                    "nome_completo": "Dr. Fulano da Silva",
                    "cpf": "123.456.789-09",
                    "numero_oab": "45.678 / BA",
                }

        yield FakeCpCursor()

    @contextmanager
    def tenant_transaction(self, organization_id: str):
        org_records = self._records_by_org.get(organization_id, [])

        class FakeTenantCursor:
            def __init__(self):
                self._result = []

            def execute(self, sql: str, params=()):
                if "FROM records r" in sql:
                    self._result = org_records
                elif "FROM record_artifacts" in sql:
                    self._result = [
                        {
                            "id": "art-1",
                            "tipo": "SCREENSHOT",
                            "nome_arquivo": "captura_01.png",
                            "tamanho_bytes": 240000,
                            "sha256_hash": "a" * 64,
                            "storage_key": f"{organization_id}/VRD-2026-0104/captura_01.png",
                            "captured_at": datetime(2026, 10, 22, 9, 32, 48),
                        }
                    ]
                elif "LEFT JOIN record_artifacts" in sql:
                    rec_id = params[0]
                    found = next((r for r in org_records if r["id"] == rec_id), None)
                    if not found:
                        self._result = []
                    else:
                        self._result = [
                            {
                                "status": found["status"],
                                "nome_arquivo": f"relatorio_forense_{rec_id}.pdf",
                                "storage_key": f"{organization_id}/{rec_id}/relatorio_forense_{rec_id}.pdf",
                                "sha256_hash": "b" * 64,
                                "tamanho_bytes": 120000,
                            }
                        ]
                else:
                    rec_id = params[0]
                    self._result = [r for r in org_records if r["id"] == rec_id]

            def fetchall(self):
                return self._result

            def fetchone(self):
                return self._result[0] if self._result else None

        yield FakeTenantCursor()


class FakeWormStorage(IWormStorageAdapter):
    def download_bytes(self, bucket: str, key: str) -> bytes:
        return b"fake-bytes"

    def upload_worm_bytes(self, bucket: str, key: str, data: bytes, content_type: str, sha256_hex: str) -> None:
        pass

    def generate_presigned_url(self, bucket: str, key: str, download_filename=None, expires_in=None) -> str:
        return f"https://minio.local/{bucket}/{key}?signed=1"


@pytest.fixture
def client():
    overrides_originais = app.dependency_overrides.copy()
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    app.dependency_overrides.update(overrides_originais)


def simular_usuario(user_id="u-1", org_id="org-1", org_role="VIEWER"):
    return AuthenticatedUser(
        id=user_id,
        nome="Usuario de Teste",
        email="teste@email.com",
        role="ADVOGADO",
        oab="45.678/BA",
        org_id=org_id,
        org_role=org_role,
    )


def test_listar_records_sem_autenticacao(client):
    assert client.get("/api/records/").status_code == 401


def test_listar_e_detalhar_records_por_organizacao(client):
    sample = [
        {
            "id": "VRD-2026-0104",
            "organization_id": "org-1",
            "created_by_user_id": "u-1",
            "titulo": "Oferta anunciada • Notebook Aurora 14",
            "url_alvo": "https://loja.orbita.example/notebook-aurora-14",
            "data_hora_inicio": datetime(2026, 10, 22, 9, 32, 10),
            "data_hora_fim": datetime(2026, 10, 22, 9, 35, 24),
            "duracao_segundos": 194,
            "num_imagens": 1,
            "num_videos": 1,
            "detalhes_resumo": "1 vídeo • 1 imagem",
            "status": "CONCLUIDO",
            "arquivo_zip_nome": "veridt_evidencia_VRD-2026-0104.zip",
            "arquivo_zip_tamanho_bytes": 48500000,
            "sha256_hash": "8d24c6f1a9b387e54f12d8c06e91a3b7c5f8482db6a19e837d84c2fa9b5816e0",
            "tsa_timestamp_token": "MIAGCSqGSIb3DQEHAqCAMIACAQEx...",
            "storage_key": "org-1/VRD-2026-0104/veridt_evidencia_VRD-2026-0104.zip",
            "correlation_id": "corr-98a7-bc12",
            "has_tsa_token": True,
        }
    ]
    app.dependency_overrides[get_current_user] = lambda: simular_usuario(org_id="org-1", org_role="VIEWER")
    app.dependency_overrides[get_tenant_router] = lambda: FakeTenantRouter({"org-1": sample})
    app.dependency_overrides[get_worm_storage] = lambda: FakeWormStorage()

    res_list = client.get("/api/records/")
    assert res_list.status_code == 200
    assert len(res_list.json()) == 1
    assert res_list.json()[0]["created_by_name"] == "Dr. Fulano da Silva"

    res_det = client.get("/api/records/VRD-2026-0104")
    assert res_det.status_code == 200
    body = res_det.json()
    assert body["integridade"]["rfc3161_ativo"] is True
    assert body["artefatos"][0]["preview_url"].startswith("https://minio.local/")

    res_rep = client.get("/api/records/VRD-2026-0104/report")
    assert res_rep.status_code == 200
    assert "relatorio_forense_VRD-2026-0104.pdf" in res_rep.json()["download_url"]

    res_zip = client.get("/api/records/VRD-2026-0104/zip")
    assert res_zip.status_code == 200
    assert "veridt_evidencia_VRD-2026-0104.zip" in res_zip.json()["download_url"]
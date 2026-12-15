from contextlib import contextmanager
from datetime import datetime
import io
import json
from unittest.mock import Mock
import zipfile

from reportlab.pdfgen import canvas

from app.database.tenant_router import ITenantConnectionRouter, TenantMetadata
from app.evidence.pipeline_handler import CaptureFinishedHandler
from app.evidence.report_generator import ForensicReportGenerator
from app.evidence.sealer import CryptographicSealer, TimestampResult, sha256_bytes
from app.evidence.worm_storage import IWormStorageAdapter
from app.evidence.zip_packager import EvidenceZipPackager
from app.notifications.templates import (
    CreditPurchaseEmailTemplate,
    OrganizationInviteEmailTemplate,
    ScreenshotCaptureEmailTemplate,
    VideoRecordingEmailTemplate,
)


def _valid_png_bytes() -> bytes:
    # PNG 1x1 válido para o ReportLab renderizar a miniatura no PDF
    import base64
    return base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )


class InMemoryWormStorage(IWormStorageAdapter):
    def __init__(self, initial: dict[str, bytes]):
        self.objects = dict(initial)

    def download_bytes(self, bucket: str, key: str) -> bytes:
        return self.objects[f"{bucket}/{key}"]

    def upload_worm_bytes(self, bucket: str, key: str, data: bytes, content_type: str, sha256_hex: str) -> None:
        self.objects[f"{bucket}/{key}"] = data

    def generate_presigned_url(self, bucket: str, key: str, download_filename=None, expires_in=None) -> str:
        return f"https://storage.local/{bucket}/{key}"


class FakePipelineRouter(ITenantConnectionRouter):
    def __init__(self, png_hash: str):
        self.png_hash = png_hash
        self.updated_status = None

    def resolve_tenant(self, organization_id: str) -> TenantMetadata:
        return TenantMetadata(
            organization_id=organization_id,
            nome="PGE Bahia (Silo Público)",
            tenancy_mode="DEDICATED_SILO",
            db_connection_key="SILO_PGE",
            storage_bucket="veridt-silo-pge",
        )

    @contextmanager
    def control_plane_transaction(self):
        class CpCur:
            def execute(self, *_args):
                pass

            def fetchone(self):
                return {
                    "nome_completo": "Dra. Maria Souza",
                    "email": "admin.pge@exemplo.gov.br",
                    "cpf": "999.888.777-66",
                    "numero_oab": "12.345/BA",
                }

        yield CpCur()

    @contextmanager
    def tenant_transaction(self, organization_id: str):
        router_ref = self

        class TenantCur:
            def __init__(self):
                self._one = None
                self._all = []

            def execute(self, sql: str, params=()):
                if "SELECT id, organization_id" in sql:
                    self._one = {
                        "id": "VRD-2026-0201",
                        "organization_id": organization_id,
                        "created_by_user_id": "22222222-2222-2222-2222-222222222222",
                        "titulo": "Licitação Irregular",
                        "url_alvo": "https://portal.exemplo.gov.br/edital",
                        "data_hora_inicio": datetime(2026, 11, 10, 14, 0, 0),
                        "data_hora_fim": datetime(2026, 11, 10, 14, 2, 0),
                        "duracao_segundos": 120,
                        "num_imagens": 1,
                        "num_videos": 0,
                        "detalhes_resumo": "1 imagem capturada",
                        "status": "PROCESSANDO",
                        "correlation_id": "corr-pge-001",
                    }
                elif "FROM record_artifacts" in sql:
                    self._all = [
                        {
                            "id": "art-png-1",
                            "tipo": "SCREENSHOT",
                            "nome_arquivo": "captura_01.png",
                            "tamanho_bytes": len(_valid_png_bytes()),
                            "sha256_hash": router_ref.png_hash,
                            "storage_key": "raw/captura_01.png",
                            "captured_at": datetime(2026, 11, 10, 14, 1, 0),
                        }
                    ]
                elif "UPDATE records" in sql:
                    router_ref.updated_status = "CONCLUIDO"

            def fetchone(self):
                return self._one

            def fetchall(self):
                return self._all

        yield TenantCur()


def test_pipeline_completo_sela_pdf_e_empacota_zip():
    png_data = _valid_png_bytes()
    png_hash = sha256_bytes(png_data)

    storage = InMemoryWormStorage({"veridt-silo-pge/raw/captura_01.png": png_data})
    router = FakePipelineRouter(png_hash=png_hash)

    # Usa sealer real para assinatura PAdES local e stub determinístico para chamada de rede TSA
    sealer = CryptographicSealer(tsa_url="https://tsa.offline.test/tsr")
    sealer.request_rfc3161_timestamp = lambda digest_hex: TimestampResult(
        tsa_url="https://tsa.offline.test/tsr",
        digest_sha256=digest_hex,
        tsr_bytes=b"FAKE-ASN1-TIMESTAMP-TOKEN",
        tsr_base64="RkFLRS1BU04xLVRJTUVTVEFNUC1UT0tFTg==",
        stamped_at_utc="2026-11-10T17:02:01+00:00",
    )

    email_sender = Mock()
    handler = CaptureFinishedHandler(
        tenant_router=router,
        storage=storage,
        sealer=sealer,
        report_generator=ForensicReportGenerator(),
        zip_packager=EvidenceZipPackager(),
        video_email_template=VideoRecordingEmailTemplate(email_sender),
        frontend_base_url="http://localhost:5173",
    )

    handler.handle(
        {
            "eventType": "capture_finished",
            "recordId": "VRD-2026-0201",
            "organizationId": "org-pge-1",
            "correlationId": "corr-pge-001",
        }
    )

    assert router.updated_status == "CONCLUIDO"
    zip_key = "veridt-silo-pge/org-pge-1/VRD-2026-0201/veridt_evidencia_VRD-2026-0201.zip"
    assert zip_key in storage.objects

    with zipfile.ZipFile(io.BytesIO(storage.objects[zip_key]), "r") as zf:
        names = set(zf.namelist())
        assert "manifest.json" in names
        assert "timestamp.tsr" in names
        assert "relatorio_forense_VRD-2026-0201.pdf" in names
        assert "evidencias/captura_01.png" in names

        pdf_content = zf.read("relatorio_forense_VRD-2026-0201.pdf")
        assert b"VeridtForensicSignature" in pdf_content
        assert zf.read("timestamp.tsr") == b"FAKE-ASN1-TIMESTAMP-TOKEN"

        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        assert manifest["artifacts"][0]["sha256"] == png_hash

    email_sender.send_html_email.assert_called_once()


def test_templates_de_notificacao_transacionais():
    sender = Mock()
    CreditPurchaseEmailTemplate(sender).handle(
        {"email": "admin@org.com", "nome": "Fulano", "packageName": "Pacote Médio", "creditsAdded": 15, "newBalance": 27, "amountPaid": "253,50"}
    )
    ScreenshotCaptureEmailTemplate(sender).handle(
        {"email": "op@org.com", "recordId": "VRD-1", "fileName": "cap.png", "sha256": "a" * 64, "urlAlvo": "https://ex.com"}
    )
    OrganizationInviteEmailTemplate(sender).handle(
        {"email": "novo@org.com", "nome": "Estagiário", "organizationName": "Escritório X", "orgRole": "VIEWER"}
    )
    assert sender.send_html_email.call_count == 3
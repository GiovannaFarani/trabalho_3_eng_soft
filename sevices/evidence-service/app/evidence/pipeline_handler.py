"""Handler do evento `capture_finished`: valida integridade, sela, empacota e notifica."""
from datetime import datetime, timezone
import logging
from typing import Any, Dict, List

from app.database.tenant_router import ITenantConnectionRouter
from app.evidence.report_generator import (
    ArtifactReportItem,
    ForensicReportData,
    ForensicReportGenerator,
)
from app.evidence.sealer import IEvidenceSealer, sha256_bytes
from app.evidence.worm_storage import IWormStorageAdapter
from app.evidence.zip_packager import EvidenceZipPackager, ZipEntryFile
from app.logging_config import log_event
from app.notifications.templates import VideoRecordingEmailTemplate

logger = logging.getLogger(__name__)


def _format_duration(seconds: int) -> str:
    mins, secs = divmod(max(0, int(seconds or 0)), 60)
    hours, mins = divmod(mins, 60)
    if hours:
        return f"{hours:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


class CaptureFinishedHandler:
    def __init__(
        self,
        tenant_router: ITenantConnectionRouter,
        storage: IWormStorageAdapter,
        sealer: IEvidenceSealer,
        report_generator: ForensicReportGenerator,
        zip_packager: EvidenceZipPackager,
        video_email_template: VideoRecordingEmailTemplate,
        frontend_base_url: str,
    ) -> None:
        self._router = tenant_router
        self._storage = storage
        self._sealer = sealer
        self._report_gen = report_generator
        self._zip_packager = zip_packager
        self._email_template = video_email_template
        self._frontend_base_url = frontend_base_url.rstrip("/")

    def handle(self, payload: Dict[str, Any]) -> None:
        record_id = payload.get("recordId") or payload.get("record_id")
        organization_id = payload.get("organizationId") or payload.get("organization_id")
        correlation_id = payload.get("correlationId") or payload.get("correlation_id") or ""

        if not record_id or not organization_id:
            raise ValueError("Payload capture_finished exige recordId e organizationId.")

        tenant_meta = self._router.resolve_tenant(organization_id)
        bucket = tenant_meta.storage_bucket

        # 1. Carrega metadados do registro e artefatos no banco do tenant
        with self._router.tenant_transaction(organization_id) as cur:
            cur.execute(
                """
                SELECT id, organization_id::text, created_by_user_id::text,
                       titulo, url_alvo, data_hora_inicio, data_hora_fim,
                       duracao_segundos, num_imagens, num_videos,
                       detalhes_resumo, status, correlation_id
                FROM records
                WHERE id = %s AND organization_id = %s::uuid
                """,
                (record_id, organization_id),
            )
            record = cur.fetchone()
            if not record:
                raise LookupError(f"Registro {record_id} não encontrado na organização {organization_id}.")

            cur.execute(
                """
                SELECT id::text, tipo, nome_arquivo, tamanho_bytes, sha256_hash, storage_key, captured_at
                FROM record_artifacts
                WHERE record_id = %s
                ORDER BY captured_at ASC
                """,
                (record_id,),
            )
            artifacts = cur.fetchall()

        # Dados do usuário responsável ficam no Control Plane (tabela users)
        with self._router.control_plane_transaction() as cp_cur:
            cp_cur.execute(
                """
                SELECT nome_completo, email, cpf, numero_oab
                FROM users
                WHERE id = %s::uuid
                """,
                (record["created_by_user_id"],),
            )
            owner = cp_cur.fetchone() or {
                "nome_completo": "Operador Veridt",
                "email": "",
                "cpf": "Não informado",
                "numero_oab": None,
            }

        # 2. Baixa artefatos do Object Storage e valida SHA-256 de origem (ADR-006)
        zip_entries: List[ZipEntryFile] = []
        report_items: List[ArtifactReportItem] = []

        for art in artifacts:
            raw_bytes = self._storage.download_bytes(bucket, art["storage_key"])
            actual_hash = sha256_bytes(raw_bytes)
            if actual_hash != art["sha256_hash"]:
                raise ValueError(
                    f"Violação de integridade no artefato {art['nome_arquivo']}: "
                    f"esperado={art['sha256_hash']} obtido={actual_hash}"
                )

            captured_str = (
                art["captured_at"].strftime("%d/%m/%Y %H:%M:%S")
                if art.get("captured_at")
                else ""
            )
            arcname = f"evidencias/{art['nome_arquivo']}"
            zip_entries.append(
                ZipEntryFile(
                    arcname=arcname,
                    content=raw_bytes,
                    sha256_hash=actual_hash,
                    tipo=art["tipo"],
                )
            )
            report_items.append(
                ArtifactReportItem(
                    tipo=art["tipo"],
                    nome_arquivo=art["nome_arquivo"],
                    tamanho_bytes=art["tamanho_bytes"],
                    sha256_hash=actual_hash,
                    captured_at=captured_str,
                    image_bytes=raw_bytes if art["tipo"] == "SCREENSHOT" else None,
                )
            )

        # 3. Gera manifesto consolidado e solicita Carimbo do Tempo RFC 3161 (ADR-020)
        inicio_str = record["data_hora_inicio"].strftime("%d/%m/%Y %H:%M:%S")
        fim_dt = record.get("data_hora_fim") or datetime.now(timezone.utc).replace(tzinfo=None)
        fim_str = fim_dt.strftime("%d/%m/%Y %H:%M:%S")
        duracao_str = _format_duration(record.get("duracao_segundos", 0))

        custody_meta = {
            "record_id": record_id,
            "organization_id": organization_id,
            "organization_name": tenant_meta.nome,
            "correlation_id": record.get("correlation_id") or correlation_id,
            "titulo": record["titulo"],
            "url_alvo": record["url_alvo"],
            "data_hora_inicio": inicio_str,
            "data_hora_fim": fim_str,
            "duracao_segundos": record.get("duracao_segundos", 0),
            "responsavel": {
                "nome": owner["nome_completo"],
                "cpf": owner["cpf"],
                "oab": owner.get("numero_oab"),
            },
        }
        manifest_bytes = self._zip_packager.build_manifest(custody_meta, zip_entries)
        manifest_sha256 = sha256_bytes(manifest_bytes)
        ts_result = self._sealer.request_rfc3161_timestamp(manifest_sha256)

        # 4. Gera Relatório PDF Forense e assina com PAdES (REQ 14 + ADR-020)
        report_data = ForensicReportData(
            record_id=record_id,
            correlation_id=custody_meta["correlation_id"],
            titulo=record["titulo"],
            url_alvo=record["url_alvo"],
            organizacao_nome=tenant_meta.nome,
            tenancy_mode=tenant_meta.tenancy_mode,
            responsavel_nome=owner["nome_completo"],
            responsavel_cpf=owner["cpf"],
            responsavel_oab=owner.get("numero_oab"),
            data_hora_inicio=inicio_str,
            data_hora_fim=fim_str,
            duracao_formatada=duracao_str,
            detalhes_resumo=record["detalhes_resumo"],
            manifest_sha256=manifest_sha256,
            tsa_server_url=ts_result.tsa_url,
            tsa_stamped_at_utc=ts_result.stamped_at_utc,
            tsa_token_preview=f"{ts_result.tsr_base64[:64]}...",
            artefatos=report_items,
        )
        unsigned_pdf = self._report_gen.generate(report_data)
        signed_pdf = self._sealer.sign_pdf_pades(
            pdf_bytes=unsigned_pdf,
            reason=f"Selagem Forense Veridt - Registro {record_id}",
            location="Brasil (UTC-03:00)",
        )
        signed_pdf_sha256 = sha256_bytes(signed_pdf)

        # 5. Empacota ZIP imutável (REQ 15)
        packaged_zip = self._zip_packager.package(
            record_id=record_id,
            media_entries=zip_entries,
            manifest_bytes=manifest_bytes,
            signed_pdf_bytes=signed_pdf,
            tsr_bytes=ts_result.tsr_bytes,
        )

        # 6. Grava PDF assinado e ZIP no Object Storage com política WORM (ADR-016)
        prefix = f"{organization_id}/{record_id}"
        pdf_storage_key = f"{prefix}/relatorio_forense_{record_id}.pdf"
        zip_storage_key = f"{prefix}/{packaged_zip.zip_filename}"

        self._storage.upload_worm_bytes(
            bucket=bucket,
            key=pdf_storage_key,
            data=signed_pdf,
            content_type="application/pdf",
            sha256_hex=signed_pdf_sha256,
        )
        self._storage.upload_worm_bytes(
            bucket=bucket,
            key=zip_storage_key,
            data=packaged_zip.zip_bytes,
            content_type="application/zip",
            sha256_hex=packaged_zip.zip_sha256,
        )

        # 7. Atualiza o banco do tenant com status CONCLUIDO, hashes e token RFC 3161
        with self._router.tenant_transaction(organization_id) as cur:
            cur.execute(
                """
                INSERT INTO record_artifacts (record_id, tipo, nome_arquivo, tamanho_bytes, sha256_hash, storage_key)
                VALUES
                    (%s, 'RELATORIO_PDF', %s, %s, %s, %s),
                    (%s, 'PACOTE_ZIP', %s, %s, %s, %s)
                """,
                (
                    record_id,
                    f"relatorio_forense_{record_id}.pdf",
                    len(signed_pdf),
                    signed_pdf_sha256,
                    pdf_storage_key,
                    record_id,
                    packaged_zip.zip_filename,
                    packaged_zip.zip_size_bytes,
                    packaged_zip.zip_sha256,
                    zip_storage_key,
                ),
            )
            cur.execute(
                """
                UPDATE records
                SET status = 'CONCLUIDO',
                    data_hora_fim = %s,
                    arquivo_zip_nome = %s,
                    arquivo_zip_tamanho_bytes = %s,
                    sha256_hash = %s,
                    tsa_timestamp_token = %s,
                    storage_key = %s
                WHERE id = %s AND organization_id = %s::uuid
                """,
                (
                    fim_dt,
                    packaged_zip.zip_filename,
                    packaged_zip.zip_size_bytes,
                    packaged_zip.zip_sha256,
                    ts_result.tsr_base64,
                    zip_storage_key,
                    record_id,
                    organization_id,
                ),
            )

        log_event(
            logging.INFO,
            "evidence_sealed",
            organization_id=organization_id,
            record_id=record_id,
            package_sha256=packaged_zip.zip_sha256,
        )

        # 8. Dispara confirmação por e-mail de conclusão da gravação (REQ 10)
        recipient_email = payload.get("email") or owner.get("email")
        if recipient_email:
            self._email_template.handle(
                {
                    "email": recipient_email,
                    "nome": owner["nome_completo"],
                    "recordId": record_id,
                    "titulo": record["titulo"],
                    "urlAlvo": record["url_alvo"],
                    "sha256": packaged_zip.zip_sha256,
                    "detailsUrl": f"{self._frontend_base_url}/records/{record_id}",
                    "correlationId": custody_meta["correlation_id"],
                    "organizationId": organization_id,
                }
            )
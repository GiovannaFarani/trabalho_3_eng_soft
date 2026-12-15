"""Empacotador do Pacote Imutável ZIP com Manifesto e Token RFC 3161 (REQ 15)."""
from dataclasses import dataclass
import io
import json
from typing import Any, Dict, List
import zipfile

from app.evidence.sealer import sha256_bytes


@dataclass(frozen=True)
class ZipEntryFile:
    arcname: str
    content: bytes
    sha256_hash: str
    tipo: str


@dataclass(frozen=True)
class PackagedZipResult:
    zip_filename: str
    zip_bytes: bytes
    zip_sha256: str
    zip_size_bytes: int


class EvidenceZipPackager:
    """Monta o pacote .zip final reunindo mídias originais, PDF PAdES, manifest.json e timestamp.tsr."""

    def build_manifest(
        self,
        record_metadata: Dict[str, Any],
        entries: List[ZipEntryFile],
    ) -> bytes:
        manifest = {
            "schema_version": "1.0",
            "generator": "Veridt Evidence & Notification Service",
            "custody": record_metadata,
            "artifacts": [
                {
                    "file": e.arcname,
                    "type": e.tipo,
                    "size_bytes": len(e.content),
                    "sha256": e.sha256_hash,
                }
                for e in entries
            ],
        }
        return json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")

    def package(
        self,
        record_id: str,
        media_entries: List[ZipEntryFile],
        manifest_bytes: bytes,
        signed_pdf_bytes: bytes,
        tsr_bytes: bytes,
    ) -> PackagedZipResult:
        zip_filename = f"veridt_evidencia_{record_id}.zip"
        buf = io.BytesIO()

        with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for item in media_entries:
                zf.writestr(item.arcname, item.content)

            zf.writestr(f"relatorio_forense_{record_id}.pdf", signed_pdf_bytes)
            zf.writestr("manifest.json", manifest_bytes)
            zf.writestr("timestamp.tsr", tsr_bytes)

        zip_bytes = buf.getvalue()
        return PackagedZipResult(
            zip_filename=zip_filename,
            zip_bytes=zip_bytes,
            zip_sha256=sha256_bytes(zip_bytes),
            zip_size_bytes=len(zip_bytes),
        )
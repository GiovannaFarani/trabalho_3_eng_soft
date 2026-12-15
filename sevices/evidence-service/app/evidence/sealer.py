"""Selagem Criptográfica Independente de Infraestrutura (ADR-020 / NR4).

1. Carimbo do Tempo RFC 3161: envia exclusivamente o digest SHA-256 à TSA,
   preservando sigilo das evidências mesmo em instalações on-premises.
2. Assinatura Digital PAdES no Relatório PDF Forense com certificado X.509.
"""
from abc import ABC, abstractmethod
import base64
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import io
import logging
import os
from typing import Optional
import urllib.request

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from pyhanko.sign import signers
import rfc3161ng

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TimestampResult:
    tsa_url: str
    digest_sha256: str
    tsr_bytes: bytes
    tsr_base64: str
    stamped_at_utc: str


class IEvidenceSealer(ABC):
    @abstractmethod
    def request_rfc3161_timestamp(self, sha256_hex: str) -> TimestampResult: ...

    @abstractmethod
    def sign_pdf_pades(self, pdf_bytes: bytes, reason: str, location: str) -> bytes: ...


class CryptographicSealer(IEvidenceSealer):
    def __init__(
        self,
        tsa_url: str,
        tsa_timeout: int = 10,
        cert_path: Optional[str] = None,
        key_path: Optional[str] = None,
        key_passphrase: Optional[str] = None,
    ) -> None:
        self._tsa_url = tsa_url
        self._tsa_timeout = tsa_timeout
        self._cert_path = cert_path
        self._key_path = key_path
        self._key_passphrase = (
            key_passphrase.encode("utf-8") if key_passphrase else None
        )

    def request_rfc3161_timestamp(self, sha256_hex: str) -> TimestampResult:
        digest_bytes = bytes.fromhex(sha256_hex)
        tsq_bytes = rfc3161ng.make_timestamp_request(
            digest=digest_bytes,
            hashname="sha256",
            include_tsa_certificate=True,
        )

        req = urllib.request.Request(
            self._tsa_url,
            data=tsq_bytes,
            headers={"Content-Type": "application/timestamp-query"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self._tsa_timeout) as resp:
            tsr_bytes = resp.read()

        # Valida sintaticamente a resposta ASN.1 TimeStampResp antes de persistir
        rfc3161ng.decode_timestamp_response(tsr_bytes)

        return TimestampResult(
            tsa_url=self._tsa_url,
            digest_sha256=sha256_hex,
            tsr_bytes=tsr_bytes,
            tsr_base64=base64.b64encode(tsr_bytes).decode("ascii"),
            stamped_at_utc=datetime.now(timezone.utc).isoformat(),
        )

    def _ensure_signing_material(self) -> tuple[str, str]:
        """Carrega certificado X.509 configurado ou gera certificado técnico local de contingência."""
        if (
            self._cert_path
            and self._key_path
            and os.path.exists(self._cert_path)
            and os.path.exists(self._key_path)
        ):
            return self._cert_path, self._key_path

        os.makedirs("/tmp/veridt_certs", exist_ok=True)
        fallback_cert = "/tmp/veridt_certs/veridt_selfsigned.crt.pem"
        fallback_key = "/tmp/veridt_certs/veridt_selfsigned.key.pem"

        if not (os.path.exists(fallback_cert) and os.path.exists(fallback_key)):
            logger.warning(
                "Certificado PAdES externo não encontrado; gerando par X.509 técnico local."
            )
            private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            subject = issuer = x509.Name(
                [
                    x509.NameAttribute(NameOID.COUNTRY_NAME, "BR"),
                    x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Veridt Evidencias Digitais"),
                    x509.NameAttribute(NameOID.COMMON_NAME, "Veridt Forensics Signer"),
                ]
            )
            now = datetime.now(timezone.utc)
            cert = (
                x509.CertificateBuilder()
                .subject_name(subject)
                .issuer_name(issuer)
                .public_key(private_key.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(now)
                .not_valid_after(now.replace(year=now.year + 5))
                .sign(private_key, hashes.SHA256())
            )
            with open(fallback_key, "wb") as f_key:
                f_key.write(
                    private_key.private_bytes(
                        encoding=serialization.Encoding.PEM,
                        format=serialization.PrivateFormat.TraditionalOpenSSL,
                        encryption_algorithm=serialization.NoEncryption(),
                    )
                )
            with open(fallback_cert, "wb") as f_cert:
                f_cert.write(cert.public_bytes(serialization.Encoding.PEM))

        return fallback_cert, fallback_key

    def sign_pdf_pades(self, pdf_bytes: bytes, reason: str, location: str) -> bytes:
        cert_path, key_path = self._ensure_signing_material()
        signer = signers.SimpleSigner.load(
            key_file=key_path,
            cert_file=cert_path,
            key_passphrase=self._key_passphrase,
        )
        meta = signers.PdfSignatureMetadata(
            field_name="VeridtForensicSignature",
            reason=reason,
            location=location,
            md_algorithm="sha256",
        )
        writer = IncrementalPdfFileWriter(io.BytesIO(pdf_bytes))
        out = io.BytesIO()
        signers.sign_pdf(writer, meta, signer=signer, output=out)
        return out.getvalue()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
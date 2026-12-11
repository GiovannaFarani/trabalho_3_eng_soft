from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib


@dataclass(frozen=True)
class CaptureArtifactResult:
    tipo: str  # SCREENSHOT | VIDEO
    nome_arquivo: str
    tamanho_bytes: int
    sha256_hash: str
    storage_key: str
    captured_at: datetime


class ICaptureEngine(ABC):
    """DIP / OCP (SOLID): abstração do motor de captura (Playwright, Selenium, Sandbox)."""

    @abstractmethod
    def capture_screenshot(self, record_id: str, org_id: str, url: str) -> CaptureArtifactResult: ...

    @abstractmethod
    def finish_video_recording(self, record_id: str, org_id: str, url: str, duration_seconds: int) -> CaptureArtifactResult: ...


class HeadlessCaptureEngine(ICaptureEngine):
    """Implementação portável que simula a captura em sandbox e calcula SHA-256 na origem (ADR-006)."""

    def capture_screenshot(self, record_id: str, org_id: str, url: str) -> CaptureArtifactResult:
        now = datetime.now(timezone.utc)
        raw_bytes = f"SCREENSHOT|{record_id}|{url}|{now.isoformat()}".encode("utf-8")
        digest = hashlib.sha256(raw_bytes).hexdigest()
        filename = f"captura_{record_id}_{int(now.timestamp())}.png"
        return CaptureArtifactResult(
            tipo="SCREENSHOT",
            nome_arquivo=filename,
            tamanho_bytes=len(raw_bytes) * 1024,
            sha256_hash=digest,
            storage_key=f"{org_id}/{record_id}/{filename}",
            captured_at=now,
        )

    def finish_video_recording(self, record_id: str, org_id: str, url: str, duration_seconds: int) -> CaptureArtifactResult:
        now = datetime.now(timezone.utc)
        raw_bytes = f"VIDEO|{record_id}|{url}|{duration_seconds}|{now.isoformat()}".encode("utf-8")
        digest = hashlib.sha256(raw_bytes).hexdigest()
        filename = f"navegacao_{record_id}.mp4"
        return CaptureArtifactResult(
            tipo="VIDEO",
            nome_arquivo=filename,
            tamanho_bytes=max(duration_seconds, 1) * 250_000,
            sha256_hash=digest,
            storage_key=f"{org_id}/{record_id}/{filename}",
            captured_at=now,
        )

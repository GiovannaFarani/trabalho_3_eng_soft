from __future__ import annotations

from abc import ABC, abstractmethod
import base64
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import logging
import os
from pathlib import Path
import shutil
import tempfile
import threading
import time
from typing import Any, Callable, Dict, Optional

from app.capture.storage import IArtifactStorage, LocalArtifactStorage

logger = logging.getLogger("capture-engine.engine")


@dataclass(frozen=True)
class CaptureArtifactResult:
    tipo: str  # SCREENSHOT | VIDEO
    nome_arquivo: str
    tamanho_bytes: int
    sha256_hash: str
    storage_key: str
    captured_at: datetime


class CaptureSessionError(RuntimeError):
    """Raised when a capture browser session cannot be started or finalized."""


class ICaptureEngine(ABC):
    """DIP / OCP (SOLID): abstração do motor de captura (Playwright, Selenium, Sandbox)."""

    def start_session(self, record_id: str, org_id: str, url: str) -> None:
        """Optional lifecycle hook invoked when a capture session starts."""

    def abort_session(self, record_id: str) -> None:
        """Optional lifecycle hook invoked to clean up an active session on error/shutdown."""

    def close_all(self) -> None:
        """Clean up all active sessions on service shutdown."""

    def get_preview_frame(self, record_id: str) -> Optional[tuple[bytes, str]]:
        """Return (image_bytes, current_url) for live viewport preview, or None if unavailable."""
        return None

    def interact(
        self,
        record_id: str,
        action: str,
        *,
        x: Optional[float] = None,
        y: Optional[float] = None,
        delta_y: Optional[float] = None,
        text: Optional[str] = None,
        key: Optional[str] = None,
        url: Optional[str] = None,
    ) -> str:
        """Execute a remote browser interaction and return the current page URL."""
        return ""

    @abstractmethod
    def capture_screenshot(self, record_id: str, org_id: str, url: str) -> CaptureArtifactResult: ...

    @abstractmethod
    def finish_video_recording(
        self, record_id: str, org_id: str, url: str, duration_seconds: int
    ) -> CaptureArtifactResult: ...


class HeadlessCaptureEngine(ICaptureEngine):
    """Implementação portável que simula a captura em sandbox e calcula SHA-256 na origem (ADR-006)."""

    def __init__(self, storage: Optional[IArtifactStorage] = None) -> None:
        self._storage = storage

    def capture_screenshot(self, record_id: str, org_id: str, url: str) -> CaptureArtifactResult:
        now = datetime.now(timezone.utc)
        raw_bytes = f"SCREENSHOT|{record_id}|{url}|{now.isoformat()}".encode("utf-8")
        digest = hashlib.sha256(raw_bytes).hexdigest()
        filename = f"captura_{record_id}_{int(now.timestamp())}.png"
        storage_key = f"{org_id}/{record_id}/{filename}"
        if self._storage is not None:
            self._storage.upload(storage_key, raw_bytes, "image/png")
        return CaptureArtifactResult(
            tipo="SCREENSHOT",
            nome_arquivo=filename,
            tamanho_bytes=len(raw_bytes),
            sha256_hash=digest,
            storage_key=storage_key,
            captured_at=now,
        )

    def finish_video_recording(
        self, record_id: str, org_id: str, url: str, duration_seconds: int
    ) -> CaptureArtifactResult:
        now = datetime.now(timezone.utc)
        raw_bytes = f"VIDEO|{record_id}|{url}|{duration_seconds}|{now.isoformat()}".encode("utf-8")
        digest = hashlib.sha256(raw_bytes).hexdigest()
        filename = f"navegacao_{record_id}.webm"
        storage_key = f"{org_id}/{record_id}/{filename}"
        if self._storage is not None:
            self._storage.upload(storage_key, raw_bytes, "video/webm")
        return CaptureArtifactResult(
            tipo="VIDEO",
            nome_arquivo=filename,
            tamanho_bytes=len(raw_bytes),
            sha256_hash=digest,
            storage_key=storage_key,
            captured_at=now,
        )


@dataclass
class _ActiveBrowserSession:
    record_id: str
    org_id: str
    url: str
    context: Any
    page: Any
    temp_dir: Path
    created_monotonic: float
    cdp: Any = None
    is_capturing: bool = False
    is_finishing: bool = False


class PlaywrightCaptureEngine(ICaptureEngine):
    """Real headless Chromium capture engine using a warm shared browser and isolated contexts."""

    _CHROMIUM_ARGS = [
        "--no-sandbox",
        "--disable-dev-shm-usage",
        "--disable-gpu",
        "--disable-extensions",
        "--disable-background-networking",
        "--disable-renderer-backgrounding",
    ]

    def __init__(
        self,
        storage: Optional[IArtifactStorage] = None,
        max_concurrent_sessions: int = 2,
        session_ttl_seconds: int = 600,
        navigation_timeout_ms: int = 30_000,
        playwright_starter: Optional[Callable[[], Any]] = None,
    ) -> None:
        self._storage = storage or LocalArtifactStorage()
        self._max_concurrent_sessions = max(1, max_concurrent_sessions)
        self._session_ttl_seconds = max(30, session_ttl_seconds)
        self._navigation_timeout_ms = max(5_000, navigation_timeout_ms)
        self._playwright_starter = playwright_starter
        self._sessions: Dict[str, _ActiveBrowserSession] = {}
        self._lock = threading.Lock()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pw-capture")
        self._playwright: Any = None
        self._browser: Any = None

    def _start_playwright(self) -> Any:
        if self._playwright_starter is not None:
            return self._playwright_starter()
        from playwright.sync_api import sync_playwright

        return sync_playwright().start()

    def _ensure_browser_in_worker(self) -> Any:
        is_connected = getattr(self._browser, "is_connected", None)
        if self._browser is not None and (not callable(is_connected) or is_connected()):
            return self._browser

        if self._playwright is None:
            self._playwright = self._start_playwright()

        self._browser = self._playwright.chromium.launch(
            headless=True,
            args=self._CHROMIUM_ARGS,
        )
        return self._browser

    def _evict_expired_locked(self) -> None:
        now_mono = time.monotonic()
        expired = [
            rid
            for rid, sess in self._sessions.items()
            if (now_mono - sess.created_monotonic) > self._session_ttl_seconds
        ]
        for rid in expired:
            sess = self._sessions.pop(rid, None)
            if sess is not None:
                logger.warning("Evicting expired capture session %s", rid)
                self._dispose_session(sess)

    def _dispose_session(self, sess: _ActiveBrowserSession) -> None:
        def _close_in_thread() -> None:
            for obj, method in ((sess.page, "close"), (sess.context, "close")):
                try:
                    if obj is not None:
                        getattr(obj, method)()
                except Exception:
                    logger.debug("Ignoring error closing %s during cleanup", method, exc_info=True)

        try:
            self._executor.submit(_close_in_thread).result(timeout=10)
        except Exception:
            logger.debug("Ignoring error disposing session on executor", exc_info=True)
        finally:
            shutil.rmtree(sess.temp_dir, ignore_errors=True)

    def start_session(self, record_id: str, org_id: str, url: str) -> None:
        with self._lock:
            self._evict_expired_locked()
            if len(self._sessions) >= self._max_concurrent_sessions:
                raise CaptureSessionError(
                    "Limite de sessões simultâneas de captura atingido. Tente novamente em instantes."
                )

            temp_dir = Path(tempfile.mkdtemp(prefix=f"veridt_{record_id}_"))

            def _launch() -> _ActiveBrowserSession:
                context = page = None
                try:
                    browser = self._ensure_browser_in_worker()
                    context = browser.new_context(
                        viewport={"width": 1280, "height": 720},
                        record_video_dir=str(temp_dir),
                        record_video_size={"width": 1280, "height": 720},
                    )
                    page = context.new_page()
                    page.goto(url, wait_until="domcontentloaded", timeout=self._navigation_timeout_ms)
                    cdp = None
                    new_cdp = getattr(context, "new_cdp_session", None)
                    if callable(new_cdp):
                        try:
                            cdp = new_cdp(page)
                        except Exception:
                            cdp = None
                    return _ActiveBrowserSession(
                        record_id=record_id,
                        org_id=org_id,
                        url=url,
                        context=context,
                        page=page,
                        cdp=cdp,
                        temp_dir=temp_dir,
                        created_monotonic=time.monotonic(),
                    )
                except Exception:
                    for obj, method in ((page, "close"), (context, "close")):
                        try:
                            if obj is not None:
                                getattr(obj, method)()
                        except Exception:
                            pass
                    raise

            try:
                sess = self._executor.submit(_launch).result(timeout=60)
                self._sessions[record_id] = sess
                logger.info("Started Playwright capture session %s for %s", record_id, url)
            except Exception as exc:
                shutil.rmtree(temp_dir, ignore_errors=True)
                raise CaptureSessionError(f"Falha ao iniciar navegador headless: {exc}") from exc

    def get_preview_frame(self, record_id: str) -> Optional[tuple[bytes, str]]:
        with self._lock:
            sess = self._sessions.get(record_id)
            if sess is None or sess.is_capturing or sess.is_finishing:
                return None

        def _snap() -> Optional[tuple[bytes, str]]:
            if sess.is_capturing or sess.is_finishing:
                return None
            jpeg_bytes: bytes
            if sess.cdp is not None:
                result = sess.cdp.send(
                    "Page.captureScreenshot",
                    {"format": "jpeg", "quality": 50, "fromSurface": True},
                )
                jpeg_bytes = base64.b64decode(result["data"])
            else:
                jpeg_bytes = sess.page.screenshot(
                    type="jpeg",
                    quality=50,
                    full_page=False,
                    animations="disabled",
                    timeout=6_000,
                )
            current_url = str(getattr(sess.page, "url", sess.url) or sess.url)
            return jpeg_bytes, current_url

        try:
            return self._executor.submit(_snap).result(timeout=8)
        except Exception:
            logger.debug("Preview frame capture failed for %s", record_id, exc_info=True)
            return None

    def interact(
        self,
        record_id: str,
        action: str,
        *,
        x: Optional[float] = None,
        y: Optional[float] = None,
        delta_y: Optional[float] = None,
        text: Optional[str] = None,
        key: Optional[str] = None,
        url: Optional[str] = None,
    ) -> str:
        with self._lock:
            sess = self._sessions.get(record_id)
        if sess is None:
            raise CaptureSessionError(
                f"Sessão de captura '{record_id}' não está ativa no motor Playwright."
            )

        def _act() -> str:
            page = sess.page
            if action == "click" and x is not None and y is not None:
                page.mouse.click(float(x), float(y))
            elif action == "scroll":
                page.mouse.wheel(0, float(delta_y if delta_y is not None else 320))
            elif action == "type" and text:
                page.keyboard.type(text)
            elif action == "press" and key:
                page.keyboard.press(key)
            elif action == "navigate" and url:
                page.goto(url, wait_until="domcontentloaded", timeout=self._navigation_timeout_ms)
            elif action == "back":
                page.go_back(wait_until="domcontentloaded", timeout=self._navigation_timeout_ms)
            elif action == "forward":
                page.go_forward(wait_until="domcontentloaded", timeout=self._navigation_timeout_ms)
            elif action == "reload":
                page.reload(wait_until="domcontentloaded", timeout=self._navigation_timeout_ms)
            else:
                raise CaptureSessionError(f"Ação de interação não suportada: {action}")

            current_url = str(getattr(page, "url", sess.url) or sess.url)
            sess.url = current_url
            return current_url

        return self._executor.submit(_act).result(timeout=35)

    def capture_screenshot(self, record_id: str, org_id: str, url: str) -> CaptureArtifactResult:
        with self._lock:
            sess = self._sessions.get(record_id)
            if sess is None:
                raise CaptureSessionError(
                    f"Sessão de captura '{record_id}' não está ativa no motor Playwright."
                )
            sess.is_capturing = True

        def _take_screenshot() -> bytes:
            try:
                return sess.page.screenshot(
                    type="png",
                    full_page=True,
                    animations="disabled",
                    timeout=12_000,
                )
            except Exception as exc:
                logger.warning(
                    "Full-page screenshot falhou/expirou para %s (%s); usando viewport.",
                    record_id,
                    exc,
                )
                return sess.page.screenshot(
                    type="png",
                    full_page=False,
                    animations="disabled",
                    timeout=10_000,
                )

        try:
            png_bytes: bytes = self._executor.submit(_take_screenshot).result(timeout=30)
        except Exception as exc:
            raise CaptureSessionError(f"Timeout ou falha ao capturar screenshot: {exc}") from exc
        finally:
            with self._lock:
                if record_id in self._sessions:
                    self._sessions[record_id].is_capturing = False

        now = datetime.now(timezone.utc)
        digest = hashlib.sha256(png_bytes).hexdigest()
        filename = f"captura_{record_id}_{int(now.timestamp())}.png"
        storage_key = f"{org_id}/{record_id}/{filename}"
        self._storage.upload(storage_key, png_bytes, "image/png")

        return CaptureArtifactResult(
            tipo="SCREENSHOT",
            nome_arquivo=filename,
            tamanho_bytes=len(png_bytes),
            sha256_hash=digest,
            storage_key=storage_key,
            captured_at=now,
        )

    def finish_video_recording(
        self, record_id: str, org_id: str, url: str, duration_seconds: int
    ) -> CaptureArtifactResult:
        with self._lock:
            sess = self._sessions.get(record_id)
            if sess is None:
                raise CaptureSessionError(
                    f"Sessão de captura '{record_id}' não está ativa para finalizar vídeo."
                )
            sess.is_finishing = True
            self._sessions.pop(record_id, None)

        def _finalize() -> bytes:
            video_path: Optional[Path] = None
            video = getattr(sess.page, "video", None)
            if video is not None:
                try:
                    video_path = Path(video.path())
                except Exception:
                    video_path = None
            try:
                sess.page.close()
            except Exception:
                pass
            try:
                sess.context.close()
            except Exception:
                logger.warning("Error closing Playwright context for %s", record_id, exc_info=True)

            # Wait briefly for Chromium to flush the .webm file to disk
            for _ in range(20):
                if video_path is None or not video_path.exists():
                    candidates = sorted(sess.temp_dir.glob("*.webm"))
                    if candidates:
                        video_path = candidates[0]
                if video_path is not None and video_path.exists() and video_path.stat().st_size > 0:
                    break
                time.sleep(0.1)

            if video_path is None or not video_path.exists():
                raise CaptureSessionError("Arquivo de vídeo .webm não foi gerado pelo Playwright.")

            return video_path.read_bytes()

        try:
            video_bytes = self._executor.submit(_finalize).result(timeout=60)
        finally:
            shutil.rmtree(sess.temp_dir, ignore_errors=True)

        now = datetime.now(timezone.utc)
        digest = hashlib.sha256(video_bytes).hexdigest()
        filename = f"navegacao_{record_id}.webm"
        storage_key = f"{org_id}/{record_id}/{filename}"
        self._storage.upload(storage_key, video_bytes, "video/webm")

        return CaptureArtifactResult(
            tipo="VIDEO",
            nome_arquivo=filename,
            tamanho_bytes=len(video_bytes),
            sha256_hash=digest,
            storage_key=storage_key,
            captured_at=now,
        )

    def abort_session(self, record_id: str) -> None:
        with self._lock:
            sess = self._sessions.pop(record_id, None)
        if sess is not None:
            logger.info("Aborting Playwright capture session %s", record_id)
            self._dispose_session(sess)

    def close_all(self) -> None:
        with self._lock:
            sessions = list(self._sessions.values())
            self._sessions.clear()
        for sess in sessions:
            self._dispose_session(sess)

        def _shutdown_browser() -> None:
            for obj, method in ((self._browser, "close"), (self._playwright, "stop")):
                try:
                    if obj is not None:
                        getattr(obj, method)()
                except Exception:
                    pass
            self._browser = None
            self._playwright = None

        try:
            self._executor.submit(_shutdown_browser).result(timeout=10)
        except Exception:
            pass
        finally:
            self._executor.shutdown(wait=False)


def build_capture_engine_from_env(storage: IArtifactStorage) -> ICaptureEngine:
    mode = (os.getenv("CAPTURE_ENGINE_MODE") or "playwright").strip().lower()
    if mode == "mock":
        logger.info("CAPTURE_ENGINE_MODE=mock; using HeadlessCaptureEngine simulator.")
        return HeadlessCaptureEngine(storage=storage)

    max_sessions = int(os.getenv("MAX_CONCURRENT_SESSIONS", "2"))
    session_ttl = int(os.getenv("SESSION_TTL_SECONDS", "600"))
    logger.info(
        "CAPTURE_ENGINE_MODE=playwright; using PlaywrightCaptureEngine (max_sessions=%d, ttl=%ds)",
        max_sessions,
        session_ttl,
    )
    return PlaywrightCaptureEngine(
        storage=storage,
        max_concurrent_sessions=max_sessions,
        session_ttl_seconds=session_ttl,
    )

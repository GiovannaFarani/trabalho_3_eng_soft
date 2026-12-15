import base64
import hashlib
from pathlib import Path
from typing import Dict, Tuple
import pytest

from app.capture.engine import (
    CaptureSessionError,
    HeadlessCaptureEngine,
    PlaywrightCaptureEngine,
)
from app.capture.storage import IArtifactStorage


class FakeStorage(IArtifactStorage):
    def __init__(self) -> None:
        self.uploads: Dict[str, Tuple[bytes, str]] = {}

    def upload(self, storage_key: str, data: bytes, content_type: str) -> None:
        self.uploads[storage_key] = (data, content_type)


class FakeVideo:
    def __init__(self, path: Path) -> None:
        self._path = path

    def path(self) -> str:
        return str(self._path)


class FakeCdpSession:
    def send(self, method: str, params: dict) -> dict:
        assert method == "Page.captureScreenshot"
        return {"data": base64.b64encode(b"\xff\xd8\xff\xe0fake-jpeg-frame").decode("ascii")}


class FakePage:
    def __init__(self, video_path: Path) -> None:
        self.visited_urls = []
        self.url = "https://example.com"
        self.closed = False
        self.video = FakeVideo(video_path)

    def goto(self, url: str, wait_until: str = "domcontentloaded", timeout: int = 30_000) -> None:
        self.visited_urls.append(url)
        self.url = url

    def screenshot(self, type: str = "png", full_page: bool = True, **kwargs) -> bytes:
        return b"\x89PNG\r\nfake-screenshot-bytes"

    def close(self) -> None:
        self.closed = True


class FakeContext:
    def __init__(self, video_dir: Path) -> None:
        self._video_path = video_dir / "session.webm"
        self.page = FakePage(self._video_path)
        self.closed = False

    def new_page(self) -> FakePage:
        return self.page

    def new_cdp_session(self, page: FakePage) -> FakeCdpSession:
        return FakeCdpSession()

    def close(self) -> None:
        self.closed = True
        self._video_path.write_bytes(b"\x1a\x45\xdf\xa3fake-webm-video-bytes")


class FakeBrowser:
    def __init__(self) -> None:
        self.closed = False
        self.contexts = []

    def new_context(self, **kwargs) -> FakeContext:
        ctx = FakeContext(Path(kwargs["record_video_dir"]))
        self.contexts.append(ctx)
        return ctx

    def close(self) -> None:
        self.closed = True


class FakeChromium:
    def __init__(self) -> None:
        self.browsers = []

    def launch(self, **kwargs) -> FakeBrowser:
        b = FakeBrowser()
        self.browsers.append(b)
        return b


class FakePlaywright:
    def __init__(self) -> None:
        self.chromium = FakeChromium()
        self.stopped = False

    def stop(self) -> None:
        self.stopped = True


def test_playwright_engine_full_lifecycle():
    storage = FakeStorage()
    created_pws = []

    def starter():
        pw = FakePlaywright()
        created_pws.append(pw)
        return pw

    engine = PlaywrightCaptureEngine(storage=storage, max_concurrent_sessions=2, playwright_starter=starter)
    engine.start_session("VRD-2026-TEST", "org-1", "https://example.com")

    preview = engine.get_preview_frame("VRD-2026-TEST")
    assert preview is not None
    assert preview[0] == b"\xff\xd8\xff\xe0fake-jpeg-frame"
    assert preview[1] == "https://example.com"

    shot = engine.capture_screenshot("VRD-2026-TEST", "org-1", "https://example.com")
    assert shot.tipo == "SCREENSHOT"
    assert shot.nome_arquivo.endswith(".png")
    assert shot.sha256_hash == hashlib.sha256(b"\x89PNG\r\nfake-screenshot-bytes").hexdigest()
    assert storage.uploads[shot.storage_key] == (b"\x89PNG\r\nfake-screenshot-bytes", "image/png")

    vid = engine.finish_video_recording("VRD-2026-TEST", "org-1", "https://example.com", 12)
    assert vid.tipo == "VIDEO"
    assert vid.nome_arquivo == "navegacao_VRD-2026-TEST.webm"
    assert vid.sha256_hash == hashlib.sha256(b"\x1a\x45\xdf\xa3fake-webm-video-bytes").hexdigest()
    assert storage.uploads[vid.storage_key] == (b"\x1a\x45\xdf\xa3fake-webm-video-bytes", "video/webm")
    assert created_pws[0].stopped is False
    engine.close_all()
    assert created_pws[0].stopped is True


def test_playwright_engine_enforces_max_concurrent_sessions():
    storage = FakeStorage()
    engine = PlaywrightCaptureEngine(
        storage=storage, max_concurrent_sessions=1, playwright_starter=FakePlaywright
    )
    engine.start_session("VRD-1", "org-1", "https://example.com")

    with pytest.raises(CaptureSessionError):
        engine.start_session("VRD-2", "org-1", "https://example.com")

    engine.abort_session("VRD-1")
    engine.start_session("VRD-2", "org-1", "https://example.com")
    engine.close_all()


def test_mock_engine_uploads_to_storage():
    storage = FakeStorage()
    engine = HeadlessCaptureEngine(storage=storage)
    shot = engine.capture_screenshot("VRD-MOCK", "org-1", "https://example.com")
    vid = engine.finish_video_recording("VRD-MOCK", "org-1", "https://example.com", 5)

    assert shot.storage_key in storage.uploads
    assert vid.storage_key in storage.uploads
    assert vid.nome_arquivo.endswith(".webm")

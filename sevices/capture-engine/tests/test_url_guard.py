import socket
import pytest

from app.capture.url_guard import UnsafeCaptureUrlError, validate_capture_url


def test_blocks_non_http_schemes():
    with pytest.raises(UnsafeCaptureUrlError):
        validate_capture_url("file:///etc/passwd")

    with pytest.raises(UnsafeCaptureUrlError):
        validate_capture_url("javascript:alert(1)")


def test_blocks_localhost_and_private_ips(monkeypatch):
    monkeypatch.delenv("ALLOW_PRIVATE_CAPTURE_URLS", raising=False)
    for bad in (
        "http://localhost:3001/health",
        "http://127.0.0.1:5432/",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/internal",
        "http://192.168.1.10/",
    ):
        with pytest.raises(UnsafeCaptureUrlError):
            validate_capture_url(bad)


def test_allows_public_ip_resolution(monkeypatch):
    monkeypatch.delenv("ALLOW_PRIVATE_CAPTURE_URLS", raising=False)
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))],
    )
    assert validate_capture_url("https://example.com/page") == "https://example.com/page"


def test_blocks_domain_resolving_to_private_ip(monkeypatch):
    monkeypatch.delenv("ALLOW_PRIVATE_CAPTURE_URLS", raising=False)
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))],
    )
    with pytest.raises(UnsafeCaptureUrlError):
        validate_capture_url("https://rebind.evil.test/")

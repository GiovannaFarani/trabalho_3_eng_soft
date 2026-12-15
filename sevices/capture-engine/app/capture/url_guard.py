"""SSRF protection for capture target URLs."""
from __future__ import annotations

import ipaddress
import os
import socket
from urllib.parse import urlparse


class UnsafeCaptureUrlError(ValueError):
    """Raised when a capture target URL points to a blocked scheme or private network."""


def _is_private_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_capture_url(url: str) -> str:
    """Validate that url is http/https and does not resolve to a private/loopback IP."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise UnsafeCaptureUrlError("Apenas URLs http:// ou https:// são permitidas para captura.")

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        raise UnsafeCaptureUrlError("URL alvo inválida: hostname ausente.")

    allow_private = (os.getenv("ALLOW_PRIVATE_CAPTURE_URLS") or "false").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    if allow_private:
        return url

    if hostname in ("localhost", "localhost.localdomain") or hostname.endswith(".local"):
        raise UnsafeCaptureUrlError("URLs apontando para localhost ou rede local não são permitidas.")

    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        pass
    else:
        if _is_private_ip(hostname):
            raise UnsafeCaptureUrlError("URLs apontando para endereços IP privados não são permitidas.")
        return url

    try:
        addr_infos = socket.getaddrinfo(hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise UnsafeCaptureUrlError(f"Não foi possível resolver o domínio alvo: {hostname}") from exc

    for info in addr_infos:
        resolved_ip = info[4][0]
        if _is_private_ip(resolved_ip):
            raise UnsafeCaptureUrlError(
                "O domínio alvo resolve para um endereço IP privado ou interno."
            )

    return url

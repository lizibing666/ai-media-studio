"""Image provider adapter. Keys stay in process settings, never in errors."""

from __future__ import annotations

import base64
import ipaddress
import json
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlparse

from app.core.config import Settings
from app.services.asset_files import max_upload_bytes

_PLACEHOLDERS = frozenset(
    {
        "",
        "placeholder",
        "replace-with-local-secret",
        "replace-with-model-name",
        "change-me",
        "https://example.invalid/v1",
    }
)
_GENERATE_TIMEOUT_SECONDS = 120
_DOWNLOAD_TIMEOUT_SECONDS = 30
_ALLOWED_PROVIDERS = frozenset({"volcengine", "local-stub"})


class ImageNotConfiguredError(Exception):
    code = "image_not_configured"


class ImageProviderError(Exception):
    code = "image_provider_error"


class ImageProviderTimeoutError(Exception):
    code = "image_provider_result_unknown"


class ImageResponseInvalidError(Exception):
    code = "image_response_invalid"


class ImageDownloadError(Exception):
    code = "image_download_failed"


@dataclass(frozen=True)
class ImageStatus:
    configured: bool
    provider: str
    model: str


@dataclass(frozen=True)
class ImageGenerationResult:
    url: str | None
    payload: bytes | None


def describe_image(settings: Settings) -> ImageStatus:
    provider = (settings.image_provider or "").strip()
    model = (settings.image_model or "").strip()
    try:
        _require_config(settings)
    except ImageNotConfiguredError:
        return ImageStatus(configured=False, provider=provider, model=model)
    return ImageStatus(configured=True, provider=provider, model=model)


def generate_image(settings: Settings, *, prompt: str) -> ImageGenerationResult:
    config = _require_config(settings)
    body = {
        "model": config.model,
        "prompt": prompt,
        "size": "1K",
        "response_format": "b64_json",
        "output_format": "jpeg",
        "watermark": True,
    }
    payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        config.generate_url,
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {config.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=_GENERATE_TIMEOUT_SECONDS) as response:
            raw = response.read()
    except TimeoutError:
        raise ImageProviderTimeoutError("provider request timed out") from None
    except urllib.error.HTTPError as exc:
        raise ImageProviderError(f"provider returned HTTP {exc.code}") from None
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, TimeoutError) or "timed out" in str(exc.reason).lower():
            raise ImageProviderTimeoutError("provider request timed out") from None
        raise ImageProviderError("provider request failed") from None
    try:
        document = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ImageResponseInvalidError("provider response is not JSON") from None
    return _parse_generation(document)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        raise ImageDownloadError("image download redirected")


def download_image(url: str) -> bytes:
    _assert_download_url(url)
    request = urllib.request.Request(url, method="GET", headers={"Accept": "image/*,*/*"})
    limit = max_upload_bytes()
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=_DOWNLOAD_TIMEOUT_SECONDS) as response:
            chunks: list[bytes] = []
            total = 0
            while True:
                chunk = response.read(64 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > limit:
                    raise ImageDownloadError("downloaded image exceeds the size limit")
                chunks.append(chunk)
    except ImageDownloadError:
        raise
    except TimeoutError:
        raise ImageDownloadError("image download timed out") from None
    except urllib.error.HTTPError as exc:
        raise ImageDownloadError(f"image download returned HTTP {exc.code}") from None
    except urllib.error.URLError:
        raise ImageDownloadError("image download failed") from None
    payload = b"".join(chunks)
    if not payload:
        raise ImageDownloadError("downloaded image is empty")
    return payload


@dataclass(frozen=True)
class _ImageConfig:
    provider: str
    model: str
    api_key: str
    generate_url: str


def _require_config(settings: Settings) -> _ImageConfig:
    provider = (settings.image_provider or "").strip()
    base = (settings.image_api_base_url or "").strip()
    key = (settings.image_api_key or "").strip()
    model = (settings.image_model or "").strip()
    if (
        provider.lower() in _PLACEHOLDERS
        or key.lower() in _PLACEHOLDERS
        or model.lower() in _PLACEHOLDERS
        or not base
        or "example.invalid" in base.lower()
        or provider.lower() not in _ALLOWED_PROVIDERS
    ):
        raise ImageNotConfiguredError
    parsed = urlparse(base)
    host = (parsed.hostname or "").lower()
    local_http = parsed.scheme == "http" and host in {"127.0.0.1", "localhost"}
    if parsed.scheme == "https" or local_http:
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ImageNotConfiguredError
        generate_url = base.rstrip("/") + "/images/generations"
        return _ImageConfig(
            provider=provider,
            model=model,
            api_key=key,
            generate_url=generate_url,
        )
    raise ImageNotConfiguredError


def _parse_generation(document: object) -> ImageGenerationResult:
    if not isinstance(document, dict):
        raise ImageResponseInvalidError("provider response is invalid")
    data = document.get("data")
    if not isinstance(data, list) or not data:
        raise ImageResponseInvalidError("provider returned no image")
    first = data[0]
    if not isinstance(first, dict):
        raise ImageResponseInvalidError("provider returned no image")
    if first.get("error"):
        raise ImageProviderError("provider returned an image error")
    url = first.get("url")
    encoded = first.get("b64_json")
    if isinstance(encoded, str) and encoded.strip():
        try:
            payload = base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError):
            raise ImageResponseInvalidError("provider returned invalid image data") from None
        if not payload:
            raise ImageResponseInvalidError("provider returned empty image data")
        if len(payload) > max_upload_bytes():
            raise ImageResponseInvalidError("provider returned an oversized image")
        return ImageGenerationResult(url=None, payload=payload)
    if isinstance(url, str) and url.strip():
        return ImageGenerationResult(url=url.strip(), payload=None)
    raise ImageResponseInvalidError("provider returned no image")


def _assert_download_url(url: str) -> None:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.username or parsed.password or parsed.fragment:
        raise ImageDownloadError("image download URL is invalid")
    local_http = parsed.scheme == "http" and host in {"127.0.0.1", "localhost"}
    if parsed.scheme != "https" and not local_http:
        raise ImageDownloadError("image download URL is invalid")
    if not host:
        raise ImageDownloadError("image download URL is invalid")
    if local_http:
        return
    try:
        infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
    except OSError:
        raise ImageDownloadError("image download host could not be resolved") from None
    for info in infos:
        address = info[4][0]
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            raise ImageDownloadError("image download URL is invalid") from None
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            raise ImageDownloadError("image download URL is invalid")

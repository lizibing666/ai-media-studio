"""Fail-closed free-quota checks. Synthesis is refused unless quota is confirmed."""

from __future__ import annotations

import hashlib
import hmac
import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlparse

from app.core.config import Settings
from app.services.voice_placeholders import configured_value

_TIMEOUT_SECONDS = 20
_ALIYUN = "aliyun-cosyvoice"
_VOLCENGINE = "volcengine"
_ELEVENLABS = "elevenlabs"


@dataclass(frozen=True)
class QuotaDecision:
    provider: str
    configured: bool
    allowed: bool
    remaining: int | None
    unit: str
    reason: str
    billing_mode: str


def inspect_all(settings: Settings, *, characters: int) -> dict[str, QuotaDecision]:
    return {
        _ALIYUN: inspect_aliyun(settings, characters=characters),
        _VOLCENGINE: inspect_volcengine(settings, characters=characters),
        _ELEVENLABS: inspect_elevenlabs(settings, characters=characters),
    }


def inspect_aliyun(settings: Settings, *, characters: int) -> QuotaDecision:
    del characters
    key = configured_value(settings.tts_aliyun_api_key)
    workspace = configured_value(settings.tts_aliyun_workspace_id)
    voice = configured_value(settings.tts_aliyun_voice)
    configured = bool(key and workspace and voice)
    if not configured:
        missing = []
        if not key:
            missing.append("API Key")
        if not workspace:
            missing.append("业务空间 ID")
        if not voice:
            missing.append("3.5 Flash 定制音色")
        return QuotaDecision(
            provider=_ALIYUN,
            configured=False,
            allowed=False,
            remaining=None,
            unit="characters",
            reason="阿里云 CosyVoice 未配置完整：" + "、".join(missing) + "。",
            billing_mode="unknown",
        )
    return QuotaDecision(
        provider=_ALIYUN,
        configured=True,
        allowed=False,
        remaining=None,
        unit="characters",
        reason=(
            "阿里云 DashScope API Key 不能查询剩余免费额度，也不能确认已开启免费额度用完即停。"
            "额度用完后默认转按量付费，因此跳过合成。"
        ),
        billing_mode="unconfirmed",
    )


def inspect_volcengine(settings: Settings, *, characters: int) -> QuotaDecision:
    api_key = _volcengine_api_key(settings)
    access_key = configured_value(settings.tts_volcengine_access_key)
    secret_key = configured_value(settings.tts_volcengine_secret_key)
    configured = bool(api_key)
    if not configured:
        return QuotaDecision(
            provider=_VOLCENGINE,
            configured=False,
            allowed=False,
            remaining=None,
            unit="characters",
            reason="火山引擎语音 API Key 未配置。",
            billing_mode="unknown",
        )
    if not access_key or not secret_key:
        return QuotaDecision(
            provider=_VOLCENGINE,
            configured=True,
            allowed=False,
            remaining=None,
            unit="characters",
            reason=(
                "火山引擎试用余量需用账号 Access Key 调用 ResourcePacksStatus 确认。"
                "当前只有语音 API Key，无法确认免费额度，跳过合成。"
            ),
            billing_mode="unconfirmed",
        )
    try:
        remaining, found_free = _volcengine_free_remaining(access_key, secret_key)
    except Exception:
        return QuotaDecision(
            provider=_VOLCENGINE,
            configured=True,
            allowed=False,
            remaining=None,
            unit="characters",
            reason="火山引擎免费额度查询失败，无法确认余量，跳过合成。",
            billing_mode="unconfirmed",
        )
    if not found_free:
        return QuotaDecision(
            provider=_VOLCENGINE,
            configured=True,
            allowed=False,
            remaining=remaining,
            unit="characters",
            reason="未查到仍有效的 seed-tts-2.0 免费试用字数包，跳过合成，避免后付费。",
            billing_mode="unconfirmed",
        )
    if remaining is None or remaining < characters:
        return QuotaDecision(
            provider=_VOLCENGINE,
            configured=True,
            allowed=False,
            remaining=remaining,
            unit="characters",
            reason="火山引擎免费试用剩余字数不足，跳过合成。",
            billing_mode="free_quota",
        )
    return QuotaDecision(
        provider=_VOLCENGINE,
        configured=True,
        allowed=True,
        remaining=remaining,
        unit="characters",
        reason="已确认 seed-tts-2.0 免费试用字数包仍覆盖本次试听。",
        billing_mode="free_quota",
    )


def inspect_elevenlabs(settings: Settings, *, characters: int) -> QuotaDecision:
    key = configured_value(settings.tts_elevenlabs_api_key)
    if not key:
        return QuotaDecision(
            provider=_ELEVENLABS,
            configured=False,
            allowed=False,
            remaining=None,
            unit="characters",
            reason="ElevenLabs API Key 未配置。",
            billing_mode="unknown",
        )
    try:
        payload = _elevenlabs_subscription(key)
    except Exception:
        return QuotaDecision(
            provider=_ELEVENLABS,
            configured=True,
            allowed=False,
            remaining=None,
            unit="characters",
            reason="ElevenLabs 订阅查询失败，无法确认免费额度，跳过合成。",
            billing_mode="unconfirmed",
        )
    tier = str(payload.get("tier") or "").strip().lower()
    used = payload.get("character_count")
    limit = payload.get("character_limit")
    extension = payload.get("max_credit_limit_extension")
    if not isinstance(used, int) or not isinstance(limit, int):
        return QuotaDecision(
            provider=_ELEVENLABS,
            configured=True,
            allowed=False,
            remaining=None,
            unit="characters",
            reason="ElevenLabs 订阅响应缺少字符额度字段，跳过合成。",
            billing_mode="unconfirmed",
        )
    remaining = max(limit - used, 0)
    if tier != "free":
        return QuotaDecision(
            provider=_ELEVENLABS,
            configured=True,
            allowed=False,
            remaining=remaining,
            unit="characters",
            reason=f"ElevenLabs 当前套餐是 {tier or 'unknown'}，不是 Free，跳过合成。",
            billing_mode="paid_plan",
        )
    if extension not in (0, "0"):
        return QuotaDecision(
            provider=_ELEVENLABS,
            configured=True,
            allowed=False,
            remaining=remaining,
            unit="characters",
            reason="ElevenLabs 仍允许超额额度，无法保证不会后付费，跳过合成。",
            billing_mode="overage_possible",
        )
    if remaining < characters:
        return QuotaDecision(
            provider=_ELEVENLABS,
            configured=True,
            allowed=False,
            remaining=remaining,
            unit="characters",
            reason="ElevenLabs Free 剩余字符不足，跳过合成。",
            billing_mode="free_quota",
        )
    return QuotaDecision(
        provider=_ELEVENLABS,
        configured=True,
        allowed=True,
        remaining=remaining,
        unit="characters",
        reason="已确认 ElevenLabs Free 剩余字符足够，且未开启超额。仅限内部非商业试听。",
        billing_mode="free_quota",
    )


def _volcengine_api_key(settings: Settings) -> str:
    dedicated = configured_value(settings.tts_volcengine_api_key)
    if dedicated:
        return dedicated
    if (settings.tts_provider or "").strip().lower() == "volcengine":
        return configured_value(settings.tts_api_key)
    return ""


def _elevenlabs_subscription(api_key: str) -> dict:
    request = urllib.request.Request(
        "https://api.elevenlabs.io/v1/user/subscription",
        method="GET",
        headers={"xi-api-key": api_key, "Accept": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:
        raw = response.read()
    payload = json.loads(raw.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("invalid subscription")
    return payload


def _volcengine_free_remaining(access_key: str, secret_key: str) -> tuple[int | None, bool]:
    body = {
        "ProjectName": "default",
        "ResourceIDs": ["seed-tts-2.0"],
        "Types": ["prepaid"],
        "PageSize": 20,
        "PageNumber": 1,
    }
    payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
    url = "https://open.volcengineapi.com/?Action=ResourcePacksStatus&Version=2025-05-20"
    headers = _volcengine_headers(access_key, secret_key, payload)
    request = urllib.request.Request(url, data=payload, method="POST", headers=headers)
    with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:
        raw = response.read()
    document = json.loads(raw.decode("utf-8"))
    result = document.get("Result") if isinstance(document, dict) else None
    packs = result.get("Packs") if isinstance(result, dict) else None
    if not isinstance(packs, list):
        return None, False
    remaining_total = 0
    found = False
    for pack in packs:
        if not isinstance(pack, dict):
            continue
        code = str(pack.get("Code") or pack.get("ConfigurationCode") or "")
        state = str(pack.get("State") or "").lower()
        if "free" not in code.lower() and "trial" not in code.lower() and "免费" not in code:
            continue
        if state and state not in {"active", "available", "effective"}:
            continue
        harvest = pack.get("Harvest") if isinstance(pack.get("Harvest"), dict) else {}
        purchased = _as_number(harvest.get("PurchasedAmount", pack.get("PurchasedAmount")))
        used = _as_number(harvest.get("CurrentUsage", pack.get("CurrentUsage")))
        if purchased is None:
            continue
        found = True
        remaining_total += max(int(purchased - (used or 0)), 0)
    if not found:
        return 0, False
    return remaining_total, True


def _as_number(value: object) -> float | None:
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        digits = "".join(ch for ch in value if ch.isdigit() or ch == ".")
        if not digits:
            return None
        try:
            return float(digits)
        except ValueError:
            return None
    return None


def _volcengine_headers(access_key: str, secret_key: str, payload: bytes) -> dict[str, str]:
    now = datetime.now(timezone.utc)
    x_date = now.strftime("%Y%m%dT%H%M%SZ")
    short_date = now.strftime("%Y%m%d")
    region = "cn-north-1"
    service = "speech_saas_prod"
    host = "open.volcengineapi.com"
    payload_hash = hashlib.sha256(payload).hexdigest()
    canonical_query = "Action=ResourcePacksStatus&Version=2025-05-20"
    signed_headers = "content-type;host;x-content-sha256;x-date"
    canonical_headers = (
        "content-type:application/json\n"
        f"host:{host}\n"
        f"x-content-sha256:{payload_hash}\n"
        f"x-date:{x_date}\n"
    )
    canonical_request = "\n".join(
        ["POST", "/", canonical_query, canonical_headers, signed_headers, payload_hash]
    )
    credential_scope = f"{short_date}/{region}/{service}/request"
    string_to_sign = "\n".join(
        [
            "HMAC-SHA256",
            x_date,
            credential_scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ]
    )
    signing_key = _volcengine_signing_key(secret_key, short_date, region, service)
    signature = hmac.new(signing_key, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    authorization = (
        f"HMAC-SHA256 Credential={access_key}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    return {
        "Content-Type": "application/json",
        "Host": host,
        "X-Date": x_date,
        "X-Content-Sha256": payload_hash,
        "Authorization": authorization,
    }


def _volcengine_signing_key(secret_key: str, short_date: str, region: str, service: str) -> bytes:
    def _hmac(key: bytes, message: str) -> bytes:
        return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()

    k_date = _hmac(secret_key.encode("utf-8"), short_date)
    k_region = _hmac(k_date, region)
    k_service = _hmac(k_region, service)
    return _hmac(k_service, "request")


def safe_https_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("audio url is not allowed")
    return url

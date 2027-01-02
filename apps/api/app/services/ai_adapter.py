"""OpenAI-compatible chat adapter. Keys stay in process settings, never in errors."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlparse

from app.core.config import Settings

_PLACEHOLDERS = frozenset(
    {
        "",
        "placeholder",
        "replace-with-local-secret",
        "replace-with-model-name",
        "change-me",
    }
)
_TIMEOUT_SECONDS = 60
_DEEPSEEK_PROVIDER = "deepseek"
_THINKING_VALUES = frozenset({"enabled", "disabled"})
SCRIPT_PROMPT_KEY = "prompts/writer/script.md"


class AiNotConfiguredError(Exception):
    code = "ai_not_configured"


class AiProviderError(Exception):
    code = "ai_provider_error"


class AiResponseInvalidError(Exception):
    code = "ai_response_invalid"


@dataclass(frozen=True)
class AiRuntime:
    provider: str
    model: str
    configured: bool


def describe_ai(settings: Settings) -> AiRuntime:
    try:
        _require_config(settings)
    except AiNotConfiguredError:
        provider = settings.ai_provider.strip()
        model = settings.ai_model.strip()
        return AiRuntime(
            provider="" if provider.lower() in _PLACEHOLDERS else provider,
            model="" if model.lower() in _PLACEHOLDERS else model,
            configured=False,
        )
    return AiRuntime(
        provider=settings.ai_provider.strip(),
        model=settings.ai_model.strip(),
        configured=True,
    )


@dataclass(frozen=True)
class ChatResult:
    text: str
    input_tokens: int
    output_tokens: int


def complete_chat(settings: Settings, *, system: str, user: str) -> str:
    return complete_chat_with_usage(settings, system=system, user=user).text


def complete_chat_with_usage(settings: Settings, *, system: str, user: str) -> ChatResult:
    config = _require_config(settings)
    body: dict[str, object] = {
        "model": config.model,
        "temperature": 0.4,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    if config.thinking is not None:
        body["thinking"] = {"type": config.thinking}
    payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        config.chat_url,
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {config.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        raise AiProviderError(f"provider returned HTTP {exc.code}") from None
    except urllib.error.URLError:
        raise AiProviderError("provider request failed") from None
    except TimeoutError:
        raise AiProviderError("provider request timed out") from None
    try:
        document = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise AiResponseInvalidError("provider response is not JSON") from None
    text = _message_text(document)
    if not text:
        raise AiResponseInvalidError("provider returned an empty script")
    usage = document.get("usage") if isinstance(document, dict) else None
    input_tokens = output_tokens = 0
    if isinstance(usage, dict):
        input_tokens = int(usage.get("prompt_tokens") or 0)
        output_tokens = int(usage.get("completion_tokens") or 0)
    if not input_tokens and not output_tokens:
        # 供应商没回 usage 时按字符数粗估，成本展示标注为估算。
        input_tokens = len(system) + len(user)
        output_tokens = len(text)
    return ChatResult(text=text, input_tokens=input_tokens, output_tokens=output_tokens)


@dataclass(frozen=True)
class _AiConfig:
    provider: str
    model: str
    api_key: str
    chat_url: str
    thinking: str | None


def _deepseek_thinking(settings: Settings) -> str:
    value = settings.ai_deepseek_thinking.strip().lower() or "disabled"
    if value not in _THINKING_VALUES:
        raise AiNotConfiguredError
    return value


def _require_config(settings: Settings) -> _AiConfig:
    provider = settings.ai_provider.strip()
    base = settings.ai_api_base_url.strip()
    key = settings.ai_api_key.strip()
    model = settings.ai_model.strip()
    if (
        provider.lower() in _PLACEHOLDERS
        or key.lower() in _PLACEHOLDERS
        or model.lower() in _PLACEHOLDERS
        or not base
        or "example.invalid" in base.lower()
    ):
        raise AiNotConfiguredError
    thinking = _deepseek_thinking(settings) if provider.lower() == _DEEPSEEK_PROVIDER else None
    parsed = urlparse(base)
    host = (parsed.hostname or "").lower()
    local_http = parsed.scheme == "http" and host in {"127.0.0.1", "localhost"}
    if parsed.scheme == "https" or local_http:
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise AiNotConfiguredError
        chat_url = base.rstrip("/") + "/chat/completions"
        return _AiConfig(
            provider=provider,
            model=model,
            api_key=key,
            chat_url=chat_url,
            thinking=thinking,
        )
    raise AiNotConfiguredError


def _message_text(document: object) -> str:
    if not isinstance(document, dict):
        return ""
    choices = document.get("choices")
    if not isinstance(choices, list) or not choices:
        return ""
    first = choices[0]
    if not isinstance(first, dict):
        return ""
    message = first.get("message")
    if not isinstance(message, dict):
        return ""
    content = message.get("content")
    if isinstance(content, str):
        return content.strip()
    return ""

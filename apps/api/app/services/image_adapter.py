"""Image provider status. This batch never calls a paid generation API."""

from __future__ import annotations

from dataclasses import dataclass

from app.core.config import Settings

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


@dataclass(frozen=True)
class ImageStatus:
    configured: bool
    provider: str
    model: str


def describe_image(settings: Settings) -> ImageStatus:
    provider = (settings.image_provider or "").strip()
    model = (settings.image_model or "").strip()
    key = (settings.image_api_key or "").strip()
    base = (settings.image_api_base_url or "").strip()
    configured = (
        provider not in _PLACEHOLDERS
        and model not in _PLACEHOLDERS
        and key not in _PLACEHOLDERS
        and base not in _PLACEHOLDERS
    )
    return ImageStatus(configured=configured, provider=provider, model=model)

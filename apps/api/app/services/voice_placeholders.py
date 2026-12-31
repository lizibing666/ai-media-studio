"""Shared placeholder checks for voice configuration. Secrets never leave this helper."""

from __future__ import annotations

PLACEHOLDERS = frozenset(
    {
        "",
        "placeholder",
        "replace-with-local-secret",
        "replace-with-model-name",
        "replace-with-speaker-id",
        "replace-with-workspace-id",
        "change-me",
        "https://example.invalid",
        "https://example.invalid/v1",
    }
)


def configured_value(raw: str | None) -> str:
    value = (raw or "").strip()
    if value.lower() in PLACEHOLDERS or "example.invalid" in value.lower():
        return ""
    return value

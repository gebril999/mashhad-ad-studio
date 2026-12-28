"""Base interfaces and exceptions for pluggable multi-engine providers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict


class ProviderError(Exception):
    """Base error raised when a provider fails."""


class QuotaExceededError(ProviderError):
    """Raised on HTTP 402/429 or simulated quota exhaustion."""


class ProviderUnavailableError(ProviderError):
    """Raised when an API key is missing or service cannot be reached."""


@dataclass
class ProviderMeta:
    id: str
    name: str
    stage: str  # "script" | "voice" | "visual" | "music"
    tier: str   # "pro" | "free" | "local"
    description_ar: str
    supports_arabic: bool = True
    requires_key: bool = True
    key_id: str = ""
    badge: str = ""

    def to_dict(self, extra: Dict[str, Any] | None = None) -> Dict[str, Any]:
        payload = {
            "id": self.id,
            "name": self.name,
            "stage": self.stage,
            "tier": self.tier,
            "description_ar": self.description_ar,
            "supports_arabic": self.supports_arabic,
            "requires_key": self.requires_key,
            "key_id": self.key_id,
            "badge": self.badge,
        }
        if extra:
            payload.update(extra)
        return payload

"""Small provider contracts for genuine external generation integrations."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from django.conf import settings


@dataclass(frozen=True)
class ModelSpec:
    """One selectable Gemini model and the thinking levels it accepts."""

    label: str
    thinking_levels: tuple[str, ...]
    note: str


# Gemini 4 Hydrogen accepts low/medium/high/xhigh and rejects "minimal";
# Flash-Lite keeps the Gemini 3 levels. "default" omits thinkingLevel entirely.
GEMINI_MODELS: dict[str, ModelSpec] = {
    "gemini-3.5-flash-lite": ModelSpec(
        label="Gemini 3.5 Flash-Lite",
        thinking_levels=("minimal", "low", "medium", "high"),
        note="Cheapest development default.",
    ),
    "gemini-4-hydrogen": ModelSpec(
        label="Gemini 4 Hydrogen",
        thinking_levels=("low", "medium", "high", "xhigh"),
        note="Faster, more factual demo model; conserve quota.",
    ),
}
DEFAULT_MODEL = "gemini-3.5-flash-lite"
THINKING_LEVEL_LABELS = {
    "default": "Model default",
    "minimal": "Minimal",
    "low": "Low",
    "medium": "Medium",
    "high": "High",
    "xhigh": "Extra high",
}


def thinking_levels_for(model: str) -> tuple[str, ...]:
    """Thinking levels valid for one model, always starting with "default"."""
    spec = GEMINI_MODELS.get(model)
    return ("default", *(spec.thinking_levels if spec else ()))


def fake_providers_enabled() -> bool:
    """The single switch between Gemini and deterministic local providers."""
    return bool(getattr(settings, "GROUNDEDCHAT_FAKE_PROVIDER", False))


@dataclass(frozen=True)
class MessageInput:
    role: str
    content: str


@dataclass(frozen=True)
class AttachmentInput:
    name: str
    mime_type: str
    data: bytes


@dataclass(frozen=True)
class GenerationRequest:
    messages: list[MessageInput]
    model: str
    thinking_level: str
    attachments: list[AttachmentInput] = field(default_factory=list)
    grounding: dict[str, object] | None = None


@dataclass(frozen=True)
class StructuredGenerationRequest:
    prompt: str
    model: str
    schema: dict[str, object]
    system_instruction: str
    max_output_tokens: int = 1024


@dataclass(frozen=True)
class GenerationResult:
    content: str
    provider: str
    model: str
    thinking_level: str
    thought_summary: str = ""
    latency_ms: int = 0
    usage: dict[str, int] = field(default_factory=dict)
    grounding: dict[str, object] | None = None

    def metadata(self, inputs: list[str]) -> dict[str, object]:
        """Return the intentionally small metadata persisted with a message."""
        values: dict[str, object] = {
            "status": "success",
            "provider": self.provider,
            "model": self.model,
            "thinking_level": self.thinking_level,
            "latency_ms": self.latency_ms,
            "inputs": inputs,
        }
        if self.thought_summary:
            values["thought_summary"] = self.thought_summary
        if self.grounding:
            values["grounding_response"] = self.grounding
        values.update(self.usage)
        return values


class ProviderError(Exception):
    """Base error with a safe, user-facing message."""

    user_message = "The selected model could not complete the request."


class ProviderConfigurationError(ProviderError):
    user_message = "Gemini is not configured yet. Add GEMINI_API_KEY locally and retry."


class ProviderRateLimitError(ProviderError):
    user_message = (
        "The selected Gemini model is currently rate limited. "
        "Try again later or explicitly select another model."
    )


class GenerationProvider(Protocol):
    def generate(self, request: GenerationRequest) -> GenerationResult:
        """Generate one response from a provider."""


class StructuredGenerationProvider(Protocol):
    def generate_structured(
        self, request: StructuredGenerationRequest
    ) -> dict[str, object]:
        """Generate one small JSON response from a provider."""


def get_generation_provider() -> GenerationProvider:
    if fake_providers_enabled():
        from .fake import BrowserFakeGenerationProvider

        return BrowserFakeGenerationProvider()
    from .gemini import GeminiGenerationProvider

    return GeminiGenerationProvider(api_key=settings.GEMINI_API_KEY)


def get_verification_provider() -> StructuredGenerationProvider:
    if fake_providers_enabled():
        from .fake import BrowserFakeVerifierProvider

        return BrowserFakeVerifierProvider()
    from .gemini import GeminiGenerationProvider

    return GeminiGenerationProvider(api_key=settings.GEMINI_API_KEY)

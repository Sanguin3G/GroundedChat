"""Small provider contracts for genuine external generation integrations."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

SUPPORTED_MODELS = ("gemini-3.5-flash-lite", "gemini-3.6-flash")
SUPPORTED_THINKING_LEVELS = ("default", "minimal", "low", "medium", "high")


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

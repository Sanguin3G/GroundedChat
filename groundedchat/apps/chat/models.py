"""Persistent chat records for the plain multimodal Gemini baseline."""

from __future__ import annotations

from django.conf import settings
from django.db import models

DEFAULT_MODEL = "gemini-3.5-flash-lite"
SUPPORTED_MODEL_CHOICES = (
    ("gemini-3.5-flash-lite", "Gemini 3.5 Flash-Lite"),
    ("gemini-3.6-flash", "Gemini 3.6 Flash"),
)
THINKING_LEVEL_CHOICES = (
    ("default", "Model default"),
    ("minimal", "Minimal"),
    ("low", "Low"),
    ("medium", "Medium"),
    ("high", "High"),
)
RAG_STRATEGY_CHOICES = (
    ("balanced", "Balanced"),
    ("strict", "Strict"),
    ("hybrid", "Hybrid"),
)


def default_generation_model() -> str:
    """Return the configured default when it is one of the supported models."""
    configured = getattr(settings, "GEMINI_DEFAULT_MODEL", DEFAULT_MODEL)
    supported = {value for value, _label in SUPPORTED_MODEL_CHOICES}
    return configured if configured in supported else DEFAULT_MODEL


def attachment_upload_to(_instance: "MessageAttachment", filename: str) -> str:
    """Keep ad-hoc files in a local, non-static runtime directory."""
    return f"chat/attachments/{filename}"


class Conversation(models.Model):
    """A local, unauthenticated conversation."""

    title = models.CharField(max_length=120, default="New conversation")
    model = models.CharField(
        max_length=64,
        choices=SUPPORTED_MODEL_CHOICES,
        default=default_generation_model,
    )
    thinking_level = models.CharField(
        max_length=16,
        choices=THINKING_LEVEL_CHOICES,
        default="default",
    )
    knowledge_base = models.ForeignKey(
        "knowledge.KnowledgeBase",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="conversations",
    )
    rag_strategy = models.CharField(
        max_length=16,
        choices=RAG_STRATEGY_CHOICES,
        default="balanced",
    )
    exploration_enabled = models.BooleanField(default=False)
    title_is_custom = models.BooleanField(default=False)
    is_pinned = models.BooleanField(default=False)
    archived_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated_at", "-id")

    def __str__(self) -> str:
        return self.title


class Message(models.Model):
    """A user or assistant message in a conversation."""

    ROLE_CHOICES = (("user", "User"), ("assistant", "Assistant"))

    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        related_name="messages",
    )
    role = models.CharField(max_length=16, choices=ROLE_CHOICES)
    content = models.TextField()
    generation_metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "id")

    def __str__(self) -> str:
        return f"{self.role}: {self.content[:60]}"


class MessageAttachment(models.Model):
    """A small ad-hoc file submitted with one user message."""

    message = models.ForeignKey(
        Message,
        on_delete=models.CASCADE,
        related_name="attachments",
    )
    file = models.FileField(upload_to=attachment_upload_to)
    original_name = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=120)
    size_bytes = models.PositiveBigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "id")

    def __str__(self) -> str:
        return self.original_name

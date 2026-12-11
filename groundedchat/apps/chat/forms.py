"""Run Settings validation and the normalization rules between settings."""

from __future__ import annotations

from django import forms

from groundedchat.apps.knowledge.models import KnowledgeBase

from .models import (
    RAG_STRATEGY_CHOICES,
    SUPPORTED_MODEL_CHOICES,
    THINKING_LEVEL_CHOICES,
    Conversation,
)
from .providers import thinking_levels_for

TRUTHY = {"1", "true", "on", "yes"}
SETTINGS_FIELDS = (
    "model",
    "thinking_level",
    "knowledge_base_id",
    "rag_strategy",
    "exploration_enabled",
)


class RunSettingsForm(forms.Form):
    """Partial updates: a field that is not posted keeps its current value."""

    model = forms.ChoiceField(
        choices=SUPPORTED_MODEL_CHOICES,
        required=False,
        error_messages={"invalid_choice": "Choose one of the supported Gemini models."},
    )
    thinking_level = forms.ChoiceField(
        choices=THINKING_LEVEL_CHOICES,
        required=False,
        error_messages={
            "invalid_choice": "Choose one of the supported thinking levels."
        },
    )
    knowledge_base = forms.CharField(required=False)
    rag_strategy = forms.ChoiceField(
        choices=RAG_STRATEGY_CHOICES,
        required=False,
        error_messages={
            "invalid_choice": "Choose Balanced, Strict, or Hybrid retrieval."
        },
    )
    exploration_enabled = forms.CharField(required=False)

    def __init__(self, data, *, conversation: Conversation) -> None:
        super().__init__(data)
        self.conversation = conversation

    def clean_knowledge_base(self) -> KnowledgeBase | None:
        if "knowledge_base" not in self.data:
            return self.conversation.knowledge_base
        value = self.cleaned_data["knowledge_base"].strip()
        if value in {"", "none", "null"}:
            return None
        knowledge_base = (
            KnowledgeBase.objects.filter(pk=int(value)).first()
            if value.isdigit()
            else None
        )
        if knowledge_base is None:
            raise forms.ValidationError("Choose one of the available knowledge bases.")
        return knowledge_base

    def first_error(self) -> str:
        return next(
            (str(message) for errors in self.errors.values() for message in errors),
            "Unable to save Run Settings.",
        )

    def save(self) -> Conversation:
        """Apply the posted values, then the cross-setting rules, and persist."""
        conversation = self.conversation
        original = {name: getattr(conversation, name) for name in SETTINGS_FIELDS}
        data = self.cleaned_data

        if data["model"]:
            conversation.model = data["model"]
        conversation.knowledge_base = data["knowledge_base"]
        if data["rag_strategy"]:
            conversation.rag_strategy = data["rag_strategy"]

        # A level the newly selected model does not accept falls back quietly;
        # the re-rendered select then only offers that model's levels.
        level = data["thinking_level"] or conversation.thinking_level
        conversation.thinking_level = (
            level if level in thinking_levels_for(conversation.model) else "default"
        )

        if "exploration_enabled" in self.data:
            enabled = data["exploration_enabled"].lower() in TRUTHY
        else:
            enabled = conversation.exploration_enabled
        # Explore needs a selected base and is never available in Strict mode.
        conversation.exploration_enabled = bool(
            enabled
            and conversation.knowledge_base_id
            and conversation.rag_strategy != "strict"
        )

        changed = [
            name.removesuffix("_id")
            for name in SETTINGS_FIELDS
            if getattr(conversation, name) != original[name]
        ]
        if changed:
            conversation.save(update_fields=(*changed, "updated_at"))
        return conversation

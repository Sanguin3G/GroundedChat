"""Small conversation lifecycle operations."""

from __future__ import annotations

from django.utils import timezone

from ..models import Conversation, MessageAttachment


def active_conversations():
    """Return active conversations with pinned items first."""
    return Conversation.objects.filter(archived_at__isnull=True).order_by(
        "-is_pinned",
        "-updated_at",
        "-id",
    )


def archived_conversations():
    """Return archived conversations with the most recently archived first."""
    return Conversation.objects.filter(archived_at__isnull=False).order_by(
        "-archived_at",
        "-updated_at",
        "-id",
    )


def archive_conversation(conversation: Conversation) -> None:
    """Hide a conversation from the active list without deleting its data."""
    if conversation.archived_at is None:
        conversation.archived_at = timezone.now()
        conversation.save(update_fields=("archived_at", "updated_at"))


def restore_conversation(conversation: Conversation) -> None:
    """Return an archived conversation to the active list."""
    if conversation.archived_at is not None:
        conversation.archived_at = None
        conversation.save(update_fields=("archived_at", "updated_at"))


def delete_conversation(conversation: Conversation) -> None:
    """Delete a conversation and its locally stored chat attachments."""
    attachments = MessageAttachment.objects.filter(message__conversation=conversation)
    for attachment in attachments:
        attachment.file.delete(save=False)
    conversation.delete()


def replacement_conversation(exclude_id: int) -> Conversation:
    """Choose the next active conversation or create a blank one."""
    replacement = active_conversations().exclude(pk=exclude_id).first()
    return replacement or Conversation.objects.create()

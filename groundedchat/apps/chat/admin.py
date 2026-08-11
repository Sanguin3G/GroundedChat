from django.contrib import admin

from .models import Conversation, Message, MessageAttachment


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ("title", "model", "thinking_level", "updated_at")
    list_filter = ("model", "thinking_level")
    search_fields = ("title",)


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ("conversation", "role", "created_at")
    list_filter = ("role",)
    search_fields = ("content",)


@admin.register(MessageAttachment)
class MessageAttachmentAdmin(admin.ModelAdmin):
    list_display = ("original_name", "mime_type", "size_bytes", "created_at")
    list_filter = ("mime_type",)
    search_fields = ("original_name",)

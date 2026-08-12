"""Django admin registrations for knowledge models will be added later."""

from django.contrib import admin

from .models import KnowledgeBase, KnowledgeDocument


@admin.register(KnowledgeBase)
class KnowledgeBaseAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "is_demo", "updated_at")
    search_fields = ("name", "slug")


@admin.register(KnowledgeDocument)
class KnowledgeDocumentAdmin(admin.ModelAdmin):
    list_display = ("title", "knowledge_base", "status", "chunk_count", "indexed_at")
    list_filter = ("status", "document_type", "knowledge_base")
    search_fields = ("title", "original_name", "sha256")

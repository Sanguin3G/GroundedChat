"""Knowledge-base and document metadata for the Day 2 RAG path."""

from __future__ import annotations

from django.db import models
from django.utils.text import slugify


class KnowledgeBase(models.Model):
    """One isolated collection of reusable knowledge."""

    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=120, unique=True)
    description = models.TextField(blank=True)
    collection_name = models.CharField(max_length=128, unique=True, blank=True)
    is_demo = models.BooleanField(default=False)
    generated_starter_questions = models.JSONField(default=list, blank=True)
    # Curated example questions from a sample manifest; never model-generated.
    sample_questions = models.JSONField(default=list, blank=True)
    starter_questions_generated_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name", "id")

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)
        if not self.collection_name:
            self.collection_name = f"groundedchat-kb-{self.pk}"
            type(self).objects.filter(pk=self.pk).update(
                collection_name=self.collection_name,
            )

    def __str__(self) -> str:
        return self.name


class KnowledgeDocument(models.Model):
    """A source file and its indexing lifecycle metadata."""

    STATUS_UPLOADED = "uploaded"
    STATUS_PROCESSING = "processing"
    STATUS_READY = "ready"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = (
        (STATUS_UPLOADED, "Uploaded"),
        (STATUS_PROCESSING, "Processing"),
        (STATUS_READY, "Ready"),
        (STATUS_FAILED, "Failed"),
    )

    knowledge_base = models.ForeignKey(
        KnowledgeBase,
        on_delete=models.CASCADE,
        related_name="documents",
    )
    title = models.CharField(max_length=180)
    original_name = models.CharField(max_length=255)
    file = models.FileField(upload_to="knowledge/documents/")
    mime_type = models.CharField(max_length=120)
    size_bytes = models.PositiveBigIntegerField(default=0)
    sha256 = models.CharField(max_length=64)
    status = models.CharField(
        max_length=16,
        choices=STATUS_CHOICES,
        default=STATUS_UPLOADED,
    )
    error_message = models.TextField(blank=True)
    page_count = models.PositiveIntegerField(null=True, blank=True)
    chunk_count = models.PositiveIntegerField(default=0)
    document_type = models.CharField(max_length=16)
    transcript_path = models.CharField(max_length=255, blank=True)
    duration_seconds = models.FloatField(null=True, blank=True)
    is_overview = models.BooleanField(default=False)
    version = models.CharField(max_length=80, blank=True)
    effective_date = models.DateField(null=True, blank=True)
    authority_rank = models.PositiveIntegerField(default=0)
    office_scope = models.CharField(max_length=120, blank=True)
    department_scope = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    indexed_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated_at", "-id")
        constraints = [
            models.UniqueConstraint(
                fields=("knowledge_base", "sha256"),
                name="unique_knowledge_document_checksum_per_base",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.knowledge_base.name}: {self.title}"


class KnowledgeGraphNode(models.Model):
    knowledge_base = models.ForeignKey(
        KnowledgeBase, on_delete=models.CASCADE, related_name="graph_nodes"
    )
    key = models.CharField(max_length=180)
    label = models.CharField(max_length=180)
    node_type = models.CharField(max_length=40, default="concept")
    properties = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("node_type", "label", "id")
        constraints = [
            models.UniqueConstraint(
                fields=("knowledge_base", "key"), name="unique_graph_node_per_base"
            )
        ]


class KnowledgeGraphEdge(models.Model):
    knowledge_base = models.ForeignKey(
        KnowledgeBase, on_delete=models.CASCADE, related_name="graph_edges"
    )
    source_node = models.ForeignKey(
        KnowledgeGraphNode, on_delete=models.CASCADE, related_name="outgoing_edges"
    )
    target_node = models.ForeignKey(
        KnowledgeGraphNode, on_delete=models.CASCADE, related_name="incoming_edges"
    )
    relation_type = models.CharField(max_length=60)
    evidence_document = models.ForeignKey(
        KnowledgeDocument, on_delete=models.CASCADE, related_name="graph_edges"
    )
    evidence_chunk_id = models.CharField(max_length=180)
    evidence_excerpt = models.TextField(blank=True)
    properties = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("relation_type", "id")

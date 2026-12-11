from django.urls import path

from . import views

app_name = "knowledge"

urlpatterns = [
    path("lab/", views.lab, name="lab"),
    path("create/", views.create_knowledge_base, name="create_knowledge_base"),
    path(
        "<int:knowledge_base_id>/explore/questions/",
        views.generate_starter_questions_view,
        name="generate_starter_questions",
    ),
    path(
        "<int:knowledge_base_id>/upload/", views.upload_document, name="upload_document"
    ),
    path(
        "document/<int:document_id>/reindex/",
        views.reindex_document,
        name="reindex_document",
    ),
    path(
        "document/<int:document_id>/row/",
        views.document_row,
        name="document_row",
    ),
    path(
        "document/<int:document_id>/inspect/",
        views.inspect_document,
        name="inspect_document",
    ),
    path(
        "document/<int:document_id>/delete/",
        views.delete_document,
        name="delete_document",
    ),
]

"""Root URL configuration for GroundedChat."""

from django.contrib import admin
from django.urls import include, path

from groundedchat.apps.knowledge import views as knowledge_views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("groundedchat.apps.chat.urls")),
    path("knowledge/", include("groundedchat.apps.knowledge.urls")),
    path("lab/", knowledge_views.lab, name="lab"),
]

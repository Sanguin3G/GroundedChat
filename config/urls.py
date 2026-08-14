"""Root URL configuration for GroundedChat."""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from groundedchat.apps.knowledge import views as knowledge_views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("groundedchat.apps.chat.urls")),
    path("knowledge/", include("groundedchat.apps.knowledge.urls")),
    path("lab/", knowledge_views.lab, name="lab"),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

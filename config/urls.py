"""Root URL configuration for GroundedChat."""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.templatetags.static import static as static_url
from django.urls import include, path
from django.views.generic import RedirectView

from groundedchat.apps.knowledge import views as knowledge_views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("groundedchat.apps.chat.urls")),
    path("knowledge/", include("groundedchat.apps.knowledge.urls")),
    path("lab/", knowledge_views.lab, name="lab"),
    # Browsers request /favicon.ico regardless of the <link rel="icon"> tag.
    path(
        "favicon.ico",
        RedirectView.as_view(url=static_url("favicon.svg"), permanent=True),
    ),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

from django.urls import path

from . import views

app_name = "chat"

urlpatterns = [
    path("", views.home, name="home"),
    path(
        "conversation/<int:conversation_id>/",
        views.conversation_page,
        name="conversation",
    ),
    path("conversations/new/", views.new_conversation, name="new_conversation"),
    path(
        "conversation/<int:conversation_id>/settings/",
        views.update_settings,
        name="update_settings",
    ),
    path(
        "conversation/<int:conversation_id>/messages/",
        views.send_message_view,
        name="send_message",
    ),
]

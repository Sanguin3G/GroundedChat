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
    path(
        "conversation/<int:conversation_id>/messages/<int:message_id>/retry/",
        views.retry_message_view,
        name="retry_message",
    ),
    path(
        "conversation/<int:conversation_id>/pin/",
        views.toggle_pin,
        name="toggle_pin",
    ),
    path(
        "conversation/<int:conversation_id>/archive/",
        views.archive,
        name="archive",
    ),
    path(
        "conversation/<int:conversation_id>/restore/",
        views.restore,
        name="restore",
    ),
    path(
        "conversation/<int:conversation_id>/delete/",
        views.delete,
        name="delete",
    ),
    path(
        "conversation/<int:conversation_id>/rename/",
        views.rename,
        name="rename",
    ),
]

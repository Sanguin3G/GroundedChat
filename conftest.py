import pytest

from groundedchat.testing import FakeGenerationProvider


@pytest.fixture(autouse=True)
def isolated_runtime(settings, tmp_path):
    """Index inside the request, and keep uploads/vectors out of `data/`."""
    settings.KNOWLEDGE_INDEX_IN_BACKGROUND = False
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.CHROMA_PERSIST_DIRECTORY = tmp_path / "chroma"


@pytest.fixture
def conversation(db):
    from groundedchat.apps.chat.models import Conversation

    return Conversation.objects.create()


@pytest.fixture
def knowledge_base(db):
    from groundedchat.apps.knowledge.models import KnowledgeBase

    return KnowledgeBase.objects.create(
        name="MacroSoft Vietnam", slug="macrosoft-test", description="Test base"
    )


@pytest.fixture
def grounded_conversation(conversation, knowledge_base):
    conversation.knowledge_base = knowledge_base
    conversation.save(update_fields=("knowledge_base", "updated_at"))
    return conversation


@pytest.fixture
def fake_provider(monkeypatch):
    """Replace the generation provider the views and services resolve."""
    from groundedchat.apps.chat.services import generation

    provider = FakeGenerationProvider()
    monkeypatch.setattr(generation, "get_generation_provider", lambda: provider)
    return provider

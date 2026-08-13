from groundedchat.apps.knowledge.models import KnowledgeBase
from groundedchat.apps.knowledge.services.scope import explicitly_named_other_base


def test_scope_guard_detects_another_configured_base_without_switching(db):
    selected = KnowledgeBase.objects.create(
        name="VinaQuick Motors", slug="vinaquick-motors"
    )
    other = KnowledgeBase.objects.create(
        name="MacroSoft Vietnam", slug="macrosoft-vietnam"
    )

    assert (
        explicitly_named_other_base(
            "How many leave days do MacroSoft employees receive?",
            selected,
            KnowledgeBase.objects.all(),
        )
        == other
    )
    selected.refresh_from_db()
    assert selected.name == "VinaQuick Motors"


def test_scope_guard_does_not_route_implicit_question(db):
    selected = KnowledgeBase.objects.create(
        name="VinaQuick Motors", slug="vinaquick-motors"
    )
    other = KnowledgeBase.objects.create(
        name="MacroSoft Vietnam", slug="macrosoft-vietnam"
    )

    assert (
        explicitly_named_other_base(
            "What are the employee leave rules?", selected, [other]
        )
        is None
    )

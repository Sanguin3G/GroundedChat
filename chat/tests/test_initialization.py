import pytest
from django.core.management import call_command


def test_root_page_returns_http_200(client) -> None:
    response = client.get("/")

    assert response.status_code == 200


def test_root_page_uses_initialization_template(client) -> None:
    response = client.get("/")

    assert "chat/initialization.html" in {
        template.name for template in response.templates if template.name
    }


@pytest.mark.django_db
def test_basic_django_configuration_is_healthy() -> None:
    call_command("check", verbosity=0)

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render


def home(request: HttpRequest) -> HttpResponse:
    """Render the small initialization proof page."""
    return render(request, "chat/initialization.html")

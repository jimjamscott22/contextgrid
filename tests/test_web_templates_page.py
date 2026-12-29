"""Legacy web UI: template names must not end up inside inline JavaScript."""

from html.parser import HTMLParser
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from web.app import app as legacy_app

NAME = """x'+alert(1)+'" onmouseover="alert(2)"""


class _DeleteForm(HTMLParser):
    """Collect the delete form's attributes, decoded the way a browser does."""

    attrs = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form" and attrs.get("action") == "/templates/7/delete":
            self.attrs = attrs


def test_template_name_is_data_not_code_in_delete_form():
    rows = [{"id": 7, "name": NAME, "default_status": "idea"}]
    with patch("web.app.models.list_templates", new=AsyncMock(return_value=rows)):
        with TestClient(legacy_app) as client:
            page = client.get("/templates")

    assert page.status_code == 200
    form = _DeleteForm()
    form.feed(page.text)
    assert "alert(1)" not in form.attrs["onsubmit"]
    assert "onmouseover" not in form.attrs
    assert form.attrs["data-name"] == NAME

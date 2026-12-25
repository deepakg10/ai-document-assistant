import io

import pytest
from docx import Document
from fastapi.testclient import TestClient
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from app.config import Settings
from app.db import Database
from app.main import create_app

PASSWORD = "correct-horse-battery"
HANDBOOK = (
    "Annual leave\nEvery employee receives 24 days of paid leave. "
    "Unused days expire on 31 March.\n\n"
    "Equipment\nReport a stolen laptop to the security team within one hour. "
    "Laptops are replaced after four years."
)


def make_pdf(*pages: str, password: str | None = None) -> bytes:
    output = io.BytesIO()
    pdf = canvas.Canvas(output, pagesize=A4, encrypt=password)
    for text in pages:
        pdf.drawString(50, 750, text)
        pdf.showPage()
    pdf.save()
    return output.getvalue()


def make_docx() -> bytes:
    document = Document()
    document.add_paragraph("Welcome text.")
    document.add_heading("Refunds", 1)
    document.add_paragraph("Refunds take ten days.")
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Shipping"
    table.rows[0].cells[1].text = "4 euros"
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


@pytest.fixture
def settings(tmp_path):
    return Settings(_env_file=None, app_password=PASSWORD, database_path=str(tmp_path / "test.db"))


@pytest.fixture
def db(settings):
    return Database(settings.database_path)


@pytest.fixture
def client(settings):
    headers = {"x-requested-with": "app"}
    return TestClient(create_app(settings), base_url="http://localhost", headers=headers)


@pytest.fixture
def signed_in(client):
    assert client.post("/api/login", json={"password": PASSWORD}).status_code == 204
    return client

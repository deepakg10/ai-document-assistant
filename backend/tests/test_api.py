import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.main import clean_name, create_app

from .conftest import HANDBOOK, PASSWORD, make_docx, make_pdf


def upload(client, name="handbook.txt", data=HANDBOOK.encode()):
    return client.post("/api/documents", files={"file": (name, data)})


def test_password_is_required():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_password="short")


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/documents"),
        ("POST", "/api/documents"),
        ("DELETE", "/api/documents/1"),
        ("POST", "/api/ask"),
        ("POST", "/api/logout"),
    ],
)
def test_everything_needs_a_login(client, method, path):
    assert client.request(method, path).status_code == 401


def test_login(client):
    assert client.post("/api/login", json={"password": "wrong"}).status_code == 401
    cookie = client.post("/api/login", json={"password": PASSWORD}).headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    codes = [client.post("/api/login", json={"password": "wrong"}).status_code for _ in range(4)]
    assert codes == [401, 401, 401, 429]


def test_logout_ends_the_session_on_the_server(signed_in):
    token = signed_in.cookies["assistant_session"]
    assert signed_in.post("/api/logout").status_code == 204
    signed_in.cookies.set("assistant_session", token)
    assert signed_in.get("/api/documents").status_code == 401


def test_cross_site_requests_are_refused(signed_in):
    headers = {"x-requested-with": ""}
    assert signed_in.post("/api/ask", json={"question": "x"}, headers=headers).status_code == 403


def test_security_headers_and_hosts(client):
    response = client.get("/api/health")
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert client.get("/api/health", headers={"host": "evil.example"}).status_code == 400


@pytest.mark.parametrize(
    ("name", "data", "question", "place"),
    [
        ("a.txt", HANDBOOK.encode(), "Who gets the stolen laptop report?", "Lines 1 to 5"),
        ("a.pdf", make_pdf("Hello", "Kites cost 20 euros."), "What do kites cost?", "Page 2"),
        ("a.docx", make_docx(), "How long do refunds take?", "Section “Refunds”"),
    ],
)
def test_upload_ask_and_delete(signed_in, name, data, question, place):
    added = upload(signed_in, name, data)
    assert added.status_code == 201
    result = signed_in.post("/api/ask", json={"question": question}).json()
    assert result["sources"][0]["place"] == place
    listed = signed_in.get("/api/documents").json()
    assert [d["name"] for d in listed["documents"]] == [name]
    path = f"/api/documents/{added.json()['id']}"
    assert signed_in.delete(path).status_code == 204
    assert signed_in.delete(path).status_code == 404
    assert signed_in.post("/api/ask", json={"question": question}).json()["kind"] == "none"


def test_refused_uploads(signed_in):
    assert upload(signed_in, "a.exe").status_code == 422
    assert upload(signed_in, "a.pdf").status_code == 422
    assert upload(signed_in).status_code == 201
    assert upload(signed_in).status_code == 409


def test_upload_size_limit(settings):
    settings.max_upload_mb = 1
    app = create_app(settings)
    client = TestClient(app, base_url="http://localhost", headers={"x-requested-with": "app"})
    client.post("/api/login", json={"password": PASSWORD})
    assert upload(client, data=b"a" * (1024 * 1024 + 1)).status_code == 413
    assert upload(client, data=b"a" * (2 * 1024 * 1024)).status_code == 413


@pytest.mark.parametrize("question", ["", "x" * 1001])
def test_question_length(signed_in, question):
    assert signed_in.post("/api/ask", json={"question": question}).status_code == 422


@pytest.mark.parametrize(
    ("name", "clean"),
    [
        ("../../etc/passwd.txt", "passwd.txt"),
        ("C:\\files\\a.pdf", "a.pdf"),
        ("a\r\n\u202eb.txt", "ab.txt"),
        ("x" * 400 + ".txt", "x" * 150 + ".txt"),
        (None, "Untitled"),
    ],
)
def test_clean_name(name, clean):
    assert clean_name(name) == clean

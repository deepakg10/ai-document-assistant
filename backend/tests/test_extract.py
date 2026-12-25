import io
import zipfile

import pytest

from app import extract as module
from app.extract import UnreadableFile, detect_kind, extract, extract_in_sandbox

from .conftest import make_docx, make_pdf


def test_pdf_pages_are_numbered():
    pdf = make_pdf("First page", "", "Third page")
    assert extract("pdf", pdf) == [("Page 1", "First page"), ("Page 3", "Third page")]


def test_docx_uses_headings_and_reads_tables():
    sections = dict(extract("docx", make_docx()))
    assert sections["Beginning"] == "Welcome text."
    assert "ten days" in sections["Section “Refunds”"]
    assert "Shipping | 4 euros" in sections["Section “Refunds”"]


def test_txt_lines_are_numbered():
    paragraph = "word " * 250
    text = f"{paragraph}\n\n{paragraph}\nlast line"
    places = [place for place, _ in module.read_txt(text.encode(), size=1_000)]
    assert places == ["Lines 1 to 2", "Lines 3 to 4"]
    assert extract("txt", "héllo".encode("utf-16")) == [("Line 1", "héllo")]


@pytest.mark.parametrize(
    ("name", "data", "message"),
    [
        ("run.exe", b"MZ", "PDF, DOCX or TXT"),
        ("noending", b"hi", "PDF, DOCX or TXT"),
        ("fake.pdf", b"hello", "not PDF"),
        ("fake.docx", b"hello", "not DOCX"),
        ("binary.txt", b"\x00\x01\x02", "not TXT"),
    ],
)
def test_content_must_match_the_name(name, data, message):
    with pytest.raises(UnreadableFile, match=message):
        detect_kind(name, data)


def test_known_kinds():
    assert detect_kind("A.PDF", make_pdf("x")) == "pdf"
    assert detect_kind("a.docx", make_docx()) == "docx"


@pytest.mark.parametrize(
    ("kind", "data", "message"),
    [
        ("pdf", b"%PDF-1.4 broken", "damaged"),
        ("docx", b"PK\x03\x04broken", "damaged"),
        ("pdf", make_pdf(""), "No text was found"),
        ("txt", b"  \n ", "No text was found"),
        ("pdf", make_pdf("secret", password="pw"), "password"),
    ],
)
def test_unusable_files(kind, data, message):
    with pytest.raises(UnreadableFile, match=message):
        extract(kind, data)


def test_limits(monkeypatch):
    monkeypatch.setattr(module, "MAX_PAGES", 1)
    monkeypatch.setattr(module, "MAX_CHARACTERS", 3)
    monkeypatch.setattr(module, "MAX_UNZIPPED", 100)
    with pytest.raises(UnreadableFile, match="pages"):
        extract("pdf", make_pdf("a", "b"))
    with pytest.raises(UnreadableFile, match="too much text"):
        extract("txt", b"hello")
    with pytest.raises(UnreadableFile, match="unpacked"):
        extract("docx", make_docx())


def test_docx_cannot_read_files_from_the_server(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP-SECRET")
    output = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(make_docx())) as old, zipfile.ZipFile(output, "w") as new:
        for item in old.infolist():
            content = old.read(item)
            if item.filename == "word/document.xml":
                text = content.decode()
                entity = f'<!DOCTYPE x [<!ENTITY e SYSTEM "file://{secret}">]>'
                text = text.replace("<w:document", entity + "<w:document", 1)
                content = text.replace("Welcome text.", "Hi &e; there").encode()
            new.writestr(item, content)
    try:
        found = str(extract("docx", output.getvalue()))
    except UnreadableFile:
        found = ""
    assert "TOP-SECRET" not in found


def test_separate_process():
    assert extract_in_sandbox("txt", b"hello", 30) == [("Line 1", "hello")]
    with pytest.raises(UnreadableFile, match="damaged"):
        extract_in_sandbox("pdf", b"%PDF-broken", 30)
    with pytest.raises(UnreadableFile, match="too long"):
        extract_in_sandbox("txt", b"hello", 0.001)
    with pytest.raises(UnreadableFile, match="damaged"):
        extract_in_sandbox("unknown", b"", 30)

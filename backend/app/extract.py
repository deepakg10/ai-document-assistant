"""Reads the text of PDF, DOCX and TXT files.

Uploaded files are untrusted. The parsers therefore run in a separate process with a time and
memory limit, so a file built to hang or fill up the memory cannot take the server down.
"""

import io
import json
import subprocess  # nosec B404
import sys
import zipfile
from pathlib import Path

MAX_CHARACTERS = 5_000_000
MAX_PAGES = 2_000
MAX_UNZIPPED = 200 * 1024 * 1024
MEMORY_LIMIT = 1536 * 1024 * 1024
KINDS = ("pdf", "docx", "txt")

Section = tuple[str, str]  # where the text is found, and the text itself


class UnreadableFile(ValueError):
    """The message is safe to show to the user."""


def detect_kind(name: str, data: bytes) -> str:
    """Checks the content as well as the file name."""
    kind = Path(name).suffix.lower().lstrip(".")
    if kind not in KINDS:
        raise UnreadableFile("Upload a PDF, DOCX or TXT file.")
    matches = {
        "pdf": b"%PDF-" in data[:1024],
        "docx": data[:4] == b"PK\x03\x04",
        "txt": data[:2] in (b"\xff\xfe", b"\xfe\xff") or b"\x00" not in data[:8192],
    }
    if not matches[kind]:
        raise UnreadableFile(f"The content of this file is not {kind.upper()}.")
    return kind


def read_pdf(data: bytes) -> list[Section]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted and not reader.decrypt(""):
        raise UnreadableFile("This PDF is protected with a password. Remove it and try again.")
    if len(reader.pages) > MAX_PAGES:
        raise UnreadableFile(f"This PDF has more than {MAX_PAGES} pages.")
    return [
        (f"Page {number}", page.extract_text() or "")
        for number, page in enumerate(reader.pages, start=1)
    ]


def read_docx(data: bytes) -> list[Section]:
    from docx import Document
    from docx.table import Table

    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if sum(item.file_size for item in archive.infolist()) > MAX_UNZIPPED:
            raise UnreadableFile("This file is too large when it is unpacked.")

    # Word files have no fixed pages, so headings show where a passage comes from.
    sections: list[tuple[str, list[str]]] = [("Beginning", [])]
    for block in Document(io.BytesIO(data)).iter_inner_content():
        if isinstance(block, Table):
            rows = [" | ".join(cell.text.strip() for cell in row.cells) for row in block.rows]
            sections[-1][1].append("\n".join(rows))
        elif block.text.strip():
            style = block.style.name if block.style else ""
            if style == "Title" or style.startswith("Heading"):
                sections.append((f"Section “{block.text.strip()[:80]}”", []))
            sections[-1][1].append(block.text)
    return [(place, "\n\n".join(parts)) for place, parts in sections]


def read_txt(data: bytes, size: int = 400) -> list[Section]:
    utf16 = data[:2] in (b"\xff\xfe", b"\xfe\xff")
    lines = data.decode("utf-16" if utf16 else "utf-8-sig", errors="replace").splitlines()
    sections: list[Section] = []
    start = length = 0
    for i, line in enumerate(lines):
        length += len(line)
        # Prefer to stop at an empty line. Stop anywhere if a section gets very long.
        if (length >= size and not line.strip()) or length >= size * 2 or i == len(lines) - 1:
            place = f"Lines {start + 1} to {i + 1}" if i > start else f"Line {start + 1}"
            sections.append((place, "\n".join(lines[start : i + 1])))
            start, length = i + 1, 0
    return sections


def extract(kind: str, data: bytes) -> list[Section]:
    readers = {"pdf": read_pdf, "docx": read_docx, "txt": read_txt}
    try:
        found = readers[kind](data)
    except UnreadableFile:
        raise
    except Exception as problem:  # parsers raise many different errors for damaged files
        raise UnreadableFile("This file is damaged or cannot be read.") from problem
    sections = [(place, text.replace("\x00", "").strip()) for place, text in found]
    sections = [s for s in sections if s[1]]
    if not sections:
        raise UnreadableFile("No text was found. Scanned pages need text recognition (OCR) first.")
    if sum(len(text) for _, text in sections) > MAX_CHARACTERS:
        raise UnreadableFile("This document contains too much text.")
    return sections


def extract_in_sandbox(kind: str, data: bytes, timeout: float) -> list[Section]:
    try:
        done = subprocess.run(  # noqa: S603  # nosec B603 - fixed command, no shell
            [sys.executable, "-m", "app.extract", kind],
            input=data,
            capture_output=True,
            timeout=timeout,
            cwd=Path(__file__).resolve().parents[1],
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise UnreadableFile("Reading this file took too long.") from None
    try:
        answer = json.loads(done.stdout)
    except ValueError:
        raise UnreadableFile("This file is damaged or cannot be read.") from None
    if "error" in answer:
        raise UnreadableFile(answer["error"])
    return [(place, text) for place, text in answer["sections"]]


def main() -> None:
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT, MEMORY_LIMIT))
    except (ImportError, ValueError, OSError):
        pass  # Windows and macOS have no such limit; the time limit still applies
    try:
        answer = {"sections": extract(sys.argv[1], sys.stdin.buffer.read())}
    except UnreadableFile as problem:
        answer = {"error": str(problem)}
    json.dump(answer, sys.stdout)


if __name__ == "__main__":
    main()

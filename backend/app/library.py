"""Stores documents as short passages and finds the ones that match a question."""

import hashlib
import json
import math
import sqlite3
import time

from .db import Database
from .extract import Section
from .words import question_terms, sentences, stems

PASSAGE_SIZE = 900


class AlreadyAdded(ValueError):
    pass


class LibraryFull(ValueError):
    pass


def split_passages(sections: list[Section], size: int = PASSAGE_SIZE) -> list[Section]:
    """Passages never cross a page or section, so every reference stays exact."""
    passages = []
    for place, text in sections:
        current = ""
        for sentence in sentences(text):
            while len(sentence) > size:  # tables and lists without punctuation
                cut = sentence.rfind(" ", size // 2, size)
                cut = cut if cut > 0 else size
                if current:
                    passages.append((place, current))
                    current = ""
                passages.append((place, sentence[:cut]))
                sentence = sentence[cut:].strip()
            if current and len(current) + len(sentence) > size:
                passages.append((place, current))
                current = ""
            current = f"{current}\n{sentence}" if current else sentence
        if current:
            passages.append((place, current))
    return passages


def add_document(
    db: Database, name: str, data: bytes, sections: list[Section], max_documents: int
) -> dict:
    passages = split_passages(sections)
    digest = hashlib.sha256(data).hexdigest()
    with db.connect() as con:
        con.execute("BEGIN IMMEDIATE")
        if con.execute("SELECT COUNT(*) FROM documents").fetchone()[0] >= max_documents:
            raise LibraryFull(f"The limit of {max_documents} documents is reached.")
        try:
            document_id = con.execute(
                "INSERT INTO documents (name, sha256, added_at, passages) VALUES (?, ?, ?, ?)",
                (name, digest, time.time(), len(passages)),
            ).lastrowid
        except sqlite3.IntegrityError:
            raise AlreadyAdded("This document has already been added.") from None
        for place, text in passages:
            passage_id = con.execute(
                "INSERT INTO passages (document_id, place, text) VALUES (?, ?, ?)",
                (document_id, place, text),
            ).lastrowid
            con.execute(
                "INSERT INTO passage_index (rowid, stems) VALUES (?, ?)",
                (passage_id, " ".join(stems(text))),
            )
    return {"id": document_id, "name": name, "passages": len(passages)}


def list_documents(db: Database) -> list[dict]:
    with db.connect() as con:
        rows = con.execute(
            "SELECT id, name, added_at, passages FROM documents ORDER BY name COLLATE NOCASE"
        ).fetchall()
    return [dict(r) for r in rows]


def delete_document(db: Database, document_id: int) -> bool:
    with db.connect() as con:
        con.execute("BEGIN IMMEDIATE")
        # This kind of index must be told the old text of each entry it should forget.
        for row in con.execute(
            "SELECT id, text FROM passages WHERE document_id = ?", (document_id,)
        ).fetchall():
            con.execute(
                "INSERT INTO passage_index (passage_index, rowid, stems) VALUES ('delete', ?, ?)",
                (row["id"], " ".join(stems(row["text"]))),
            )
        return con.execute("DELETE FROM documents WHERE id = ?", (document_id,)).rowcount == 1


def search(
    db: Database, question: str, document_ids: list[int] | None = None, limit: int = 6
) -> tuple[list[dict], dict[str, float]]:
    """Returns the best passages and the weight of each question word (rare words weigh more)."""
    terms = question_terms(question)
    if not terms:
        return [], {}
    # Terms hold only letters and digits. The quotes keep words such as OR and NOT plain text.
    quoted = {t: '"' + t.replace('"', "") + '"' for t in terms}
    with db.connect() as con:
        total = con.execute("SELECT COUNT(*) FROM passages").fetchone()[0]
        weights = {}
        for term, text in quoted.items():
            found = con.execute(
                "SELECT COUNT(*) FROM passage_index WHERE passage_index MATCH ?", (text,)
            ).fetchone()[0]
            weights[term] = math.log(1 + (total - found + 0.5) / (found + 0.5))
        rows = con.execute(
            "SELECT p.id, p.document_id, p.place, p.text, d.name "
            "FROM passage_index JOIN passages p ON p.id = passage_index.rowid "
            "JOIN documents d ON d.id = p.document_id "
            "WHERE passage_index MATCH ? "
            "AND (? IS NULL OR p.document_id IN (SELECT value FROM json_each(?))) "
            "ORDER BY bm25(passage_index) LIMIT ?",
            (
                " OR ".join(quoted.values()),
                None if document_ids is None else 1,
                json.dumps(document_ids or []),
                limit,
            ),
        ).fetchall()
    return [dict(r) for r in rows], weights

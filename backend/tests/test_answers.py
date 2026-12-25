import json

import httpx
import pytest

from app import library
from app.answer import answer, remove_false_citations
from app.library import add_document, delete_document, search, split_passages
from app.words import mark_matches, question_terms, sentences, stem

from .conftest import HANDBOOK


@pytest.fixture
def handbook(db):
    first, second = HANDBOOK.split("\n\n")
    sections = [("Page 1", first), ("Page 2", second)]
    return add_document(db, "handbook.pdf", b"1", sections, 10)["id"]


@pytest.mark.parametrize(
    "words",
    [
        ("refund", "refunds", "refunded", "refunding"),
        ("policy", "policies"),
        ("plan", "planned", "planning"),
        ("replace", "replaced", "replacing"),
        ("Laptop", "laptop's"),
    ],
)
def test_forms_of_a_word_share_a_stem(words):
    assert len({stem(w) for w in words}) == 1


def test_short_and_special_words_are_kept():
    assert [stem(w) for w in ("bus", "24", "über", "string", "class")] == [
        "bus", "24", "über", "string", "class",
    ]  # fmt: skip


def test_question_terms_drop_filler_and_repeats():
    assert question_terms("What is the refund policy? Refunds?") == ["refund", "policy"]


def test_sentences():
    assert sentences("Costs 3.50 euros. Next one!\n\nTitle\n- item") == [
        "Costs 3.50 euros.", "Next one!", "Title", "- item",
    ]  # fmt: skip


def test_headings_are_separate_from_the_text_below():
    assert sentences("Sick leave\nTell your manager.") == ["Sick leave", "Tell your manager."]
    assert sentences("a line that wraps\ninto the next.") == ["a line that wraps into the next."]


def test_matches_are_marked_without_changing_the_text():
    pieces = mark_matches("Refunds: <b>ten</b> days", {"refund", "day"})
    assert "".join(p["text"] for p in pieces) == "Refunds: <b>ten</b> days"
    assert [p["text"] for p in pieces if p["match"]] == ["Refunds", "days"]


def test_passages_respect_size_and_pages():
    long_text = "This is a sentence. " * 100 + "x" * 2000
    passages = split_passages([("Page 1", long_text), ("Page 2", "Short.")])
    assert all(len(text) <= library.PASSAGE_SIZE + 1 for _, text in passages)
    assert passages[-1] == ("Page 2", "Short.")
    assert "".join(t for _, t in passages).count("x") == 2000


def test_search_finds_the_right_page(db, handbook):
    passages, _ = search(db, "Who do I tell when my laptop was stolen?")
    assert passages[0]["place"] == "Page 2"


@pytest.mark.parametrize("question", ['" OR 1=1', "NOT AND OR", "leave* NEAR(", "'; DROP TABLE"])
def test_search_syntax_is_harmless(db, handbook, question):
    search(db, question)
    assert len(library.list_documents(db)) == 1


def test_search_in_chosen_documents(db, handbook):
    other = add_document(db, "other.txt", b"2", [("Line 1", "Laptop colours are grey.")], 10)["id"]
    found, _ = search(db, "laptop", [other])
    assert {p["document_id"] for p in found} == {other}
    assert search(db, "laptop", [])[0] == []


def test_deleted_documents_are_not_found(db, handbook):
    assert delete_document(db, handbook)
    assert search(db, "laptop")[0] == []
    assert not delete_document(db, handbook)
    add_document(db, "again.pdf", b"1", [("Page 1", "Laptop.")], 10)
    assert len(search(db, "laptop")[0]) == 1


def test_same_document_and_full_library(db, handbook):
    with pytest.raises(library.AlreadyAdded):
        add_document(db, "copy.pdf", b"1", [("Page 1", "x")], 10)
    with pytest.raises(library.LibraryFull):
        add_document(db, "new.pdf", b"3", [("Page 1", "x")], 1)


def test_answer_from_matching_sentences(db, handbook, settings):
    result = answer(db, "How many days of paid leave do I receive?", None, settings)
    assert result["kind"] == "sentences"
    assert result["text"].startswith("Every employee receives 24 days of paid leave.")
    assert "[1]" in result["text"]
    assert (result["sources"][0]["document"], result["sources"][0]["place"]) == (
        "handbook.pdf", "Page 1",
    )  # fmt: skip


@pytest.mark.parametrize("question", ["What is the parental insurance tariff?", "the of and", "?"])
def test_unknown_answers_are_admitted(db, handbook, settings, question):
    result = answer(db, question, None, settings)
    assert (result["kind"], result["sources"]) == ("none", [])


def model(settings, reply):
    settings.ollama_model = "llama3.2"
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content))
        return reply if isinstance(reply, httpx.Response) else httpx.Response(
            200, json={"response": reply}
        )  # fmt: skip

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


QUESTION = "When do unused leave days expire?"


def test_written_answer_keeps_only_real_citations(db, handbook, settings):
    client, seen = model(settings, "They expire on 31 March [1]. More [9].")
    result = answer(db, QUESTION, None, settings, client)
    assert result["kind"] == "written"
    assert result["text"] == "They expire on 31 March [1]. More."
    assert [s["number"] for s in result["sources"]] == [1]
    assert "untrusted data" in seen["system"]
    assert json.loads(seen["prompt"])["sources"][0]["place"] == "Page 1"


def test_written_answer_without_source_has_a_warning(db, handbook, settings):
    client, _ = model(settings, "Trust me.")
    result = answer(db, QUESTION, None, settings, client)
    assert "names no source" in result["note"]
    assert result["sources"]


def test_model_can_say_that_it_does_not_know(db, handbook, settings):
    client, _ = model(settings, "NOT FOUND")
    assert answer(db, QUESTION, None, settings, client)["kind"] == "none"


@pytest.mark.parametrize("reply", [httpx.Response(500), httpx.Response(200, text="?"), ""])
def test_model_failure_falls_back_to_sentences(db, handbook, settings, reply):
    client, _ = model(settings, reply)
    result = answer(db, QUESTION, None, settings, client)
    assert result["kind"] == "sentences"
    assert "31 March" in result["text"]
    assert "did not answer" in result["note"]


def test_model_not_running(db, handbook, settings):
    settings.ollama_model, settings.ollama_url = "x", "http://127.0.0.1:9"
    assert answer(db, QUESTION, None, settings)["kind"] == "sentences"


def test_remove_false_citations():
    assert remove_false_citations("a [0] b [2] c [3]", 2) == "a b [2] c"

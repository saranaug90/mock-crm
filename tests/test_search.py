import pytest

from mock_crm.rag import search as search_module
from mock_crm.rag.chunking import Chunk
from mock_crm.rag.search import search, cosine

def test_cosine():
    assert cosine([1, 0], [1, 0]) == 1.0  # same direction
    assert cosine([1, 0], [0, 1]) == 0.0  # unrelated
    assert cosine([1, 1], [1, 0]) == pytest.approx(0.707, abs=0.001)  # in between

def make_chunk(name: str) -> Chunk:
    return Chunk(article=name, title=name, section="s", text=name)

def test_search_returns_closest_first(monkeypatch):
    # No real model: the question always "means" [1, 0].
    monkeypatch.setattr(search_module, "embed", lambda texts: [[1.0, 0.0]])
    chunks = [make_chunk("far"), make_chunk("close"), make_chunk("middle")]
    vectors = [[0.0, 1.0], [1.0, 0.0], [1.0, 1.0]]

    hits = search("any question", chunks, vectors, k=2)

    assert [h.chunk.article for h in hits] == ["close", "middle"]
    assert hits[0].score == pytest.approx(1.0)


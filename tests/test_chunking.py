from pathlib import Path

from mock_crm.rag.chunking import chunk_article, load_chunks

ARTICLE = """# Resetting your password

Intro text.

## How to reset

Step one.

## Empty section

## If it fails

Wait five minutes.
"""


def test_one_chunk_per_section(tmp_path: Path):
    path = tmp_path / "password-reset.md"
    path.write_text(ARTICLE, encoding="utf-8")

    chunks = chunk_article(path)

    assert [c.section for c in chunks] == ["Overview", "How to reset", "If it fails"]
    assert chunks[1].article == "password-reset"
    assert chunks[1].text == "Resetting your password - How to reset\nStep one."


def test_load_chunks_reads_every_article(tmp_path: Path):
    (tmp_path / "a.md").write_text("# A\n\n## One\n\nx\n", encoding="utf-8")
    (tmp_path / "b.md").write_text("# B\n\n## Two\n\ny\n", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("not an article", encoding="utf-8")

    chunks = load_chunks(tmp_path)

    assert [c.article for c in chunks] == ["a", "b"]
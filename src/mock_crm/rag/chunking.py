"""Split support articles into chunks: one chunk per section."""

from pathlib import Path

from pydantic import BaseModel

ARTICLES_DIR = Path("data/articles")


class Chunk(BaseModel):
    article: str  # the file name without .md, e.g. "password-reset"
    title: str  # the article's "# " heading
    section: str  # the section's "## " heading
    text: str  # what gets searched: title, section and body together


def make_chunk(article: str, title: str, section: str, body: list[str]) -> Chunk | None:
    """One chunk, or None if the section has no text."""
    text = "\n".join(body).strip()
    if not text:
        return None
    return Chunk(article=article, title=title, section=section, text=f"{title} - {section}\n{text}")


def chunk_article(path: Path) -> list[Chunk]:
    """Split one article at its '## ' headings."""
    article = path.stem
    title = article
    section = "Overview"
    body: list[str] = []
    chunks: list[Chunk] = []

    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            title = line[2:].strip()
        elif line.startswith("## "):
            chunk = make_chunk(article, title, section, body)
            if chunk:
                chunks.append(chunk)
            section = line[3:].strip()
            body = []
        else:
            body.append(line)

    chunk = make_chunk(article, title, section, body)
    if chunk:
        chunks.append(chunk)
    return chunks


def load_chunks(folder: Path = ARTICLES_DIR) -> list[Chunk]:
    """Every chunk of every article in the folder."""
    chunks: list[Chunk] = []
    for path in sorted(folder.glob("*.md")):
        chunks.extend(chunk_article(path))
    return chunks


if __name__ == "__main__":
    all_chunks = load_chunks()
    print(f"{len(all_chunks)} chunks from {len({c.article for c in all_chunks})} articles\n")
    for c in all_chunks:
        print(f"{c.article:<24} {c.section:<45} {len(c.text.split()):>4} words")
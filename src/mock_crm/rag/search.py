"""Find the chunks whose meaning is closest to a question."""

import math
from functools import cache

from fastembed import TextEmbedding
from pydantic import BaseModel

from mock_crm.rag.chunking import Chunk, load_chunks

MODEL_NAME = "BAAI/bge-small-en-v1.5"

class Hit(BaseModel):
    chunk: Chunk
    score: float # cosine similarity: closer to 1 means closer in meaning

@cache
def get_model() -> TextEmbedding:
    """Load the embedding model once; later calls reuse it."""
    return TextEmbedding(MODEL_NAME)

def embed(texts: list[str]) -> list[list[float]]:
    """Turn each text into a list of numbers that represents its meaning."""
    vectors = []
    for vector in get_model().embed(texts):
        vectors.append([float(x) for x in vector])
    return vectors

def cosine(a: list[float], b: list[float]) -> float:
    """How closely two vectors point the same way: 1 same, 0 unrelated."""
    dot = sum(x * y for x, y in zip(a,b))
    lenght_a = math.sqrt(sum(x*x for x in a))
    lenght_b = math.sqrt(sum(y*y for y in b))
    return dot /( lenght_a*lenght_b)

def search(question: str, chunks: list[Chunk], vectors: list[list[float]], k: int = 3) -> list[Chunk]:
    """The k chunks closest in meaning to the question, best first."""
    question_vector = embed([question])[0]
    hits = [Hit(chunk=c,score=cosine(question_vector,v)) for c,v in zip(chunks, vectors)]
    hits.sort(key=lambda hit: hit.score, reverse=True)
    return hits[:k]


def main() -> None:
    chunks = load_chunks()
    print(f"Embedding {len(chunks)} chunks...")
    vectors = embed([c.text for c in chunks])
    print(f"Each chunk is now {len(vectors[0])} numbers. Ask a question (empty line to quit).")
    while True:
        question = input("\nQuestion: ").strip()
        if not question:
            break
        for hit in search(question, chunks, vectors):
            print(f"  {hit.score:.3f}  {hit.chunk.article} / {hit.chunk.section}")


if __name__ == "__main__":
    main()

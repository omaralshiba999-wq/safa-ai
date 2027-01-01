from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

_TOKEN_RE = re.compile(r"[\w\u0600-\u06FF]+", re.UNICODE)

# Small bilingual stop-word set; enough to keep TF-IDF focused on content words.
_STOP_WORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "is", "are", "what", "how",
    "في", "من", "إلى", "على", "أن", "إن", "ما", "هو", "هي", "هل", "مع", "عن",
}


def tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text) if t.lower() not in _STOP_WORDS]


def chunk_text(text: str, max_chars: int = 900, overlap: int = 120) -> list[str]:
    """Split text into overlapping chunks, preferring paragraph boundaries."""
    cleaned = re.sub(r"\n{3,}", "\n\n", text.strip())
    if not cleaned:
        return []
    paragraphs = [p.strip() for p in cleaned.split("\n\n") if p.strip()]
    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        if len(paragraph) > max_chars:
            if current.strip():
                chunks.append(current.strip())
                current = ""
            remaining = paragraph
            while len(remaining) > max_chars:
                chunks.append(remaining[:max_chars].strip())
                remaining = remaining[max_chars - overlap:]
            paragraph = remaining
        piece = paragraph
        if current and len(current) + len(piece) + 2 > max_chars:
            chunks.append(current.strip())
            current = (current[-overlap:] + "\n\n" + piece) if overlap else piece
        else:
            current = f"{current}\n\n{piece}" if current else piece
    if current.strip():
        chunks.append(current.strip())
    return [c for c in chunks if c]


class TfidfIndex:
    """Dependency-free TF-IDF cosine search over document chunks."""

    def __init__(self, chunks: list[dict[str, Any]]):
        self.chunks = chunks
        self._tf: list[Counter[str]] = []
        document_frequency: Counter[str] = Counter()
        for chunk in chunks:
            counts = Counter(tokenize(chunk["text"]))
            self._tf.append(counts)
            document_frequency.update(counts.keys())
        total = max(len(chunks), 1)
        self._idf = {
            term: math.log((1 + total) / (1 + df)) + 1.0
            for term, df in document_frequency.items()
        }
        self._vectors = [self._vectorize(counts) for counts in self._tf]

    def _vectorize(self, counts: Counter[str]) -> dict[str, float]:
        vector = {
            term: (1.0 + math.log(count)) * self._idf.get(term, 1.0)
            for term, count in counts.items()
        }
        norm = math.sqrt(sum(v * v for v in vector.values())) or 1.0
        return {term: value / norm for term, value in vector.items()}

    def search(self, query: str, limit: int = 4) -> list[dict[str, Any]]:
        if not self.chunks:
            return []
        query_vector = self._vectorize(Counter(tokenize(query)))
        if not query_vector:
            return []
        scored: list[tuple[float, dict[str, Any]]] = []
        for chunk, vector in zip(self.chunks, self._vectors):
            score = sum(query_vector[t] * vector.get(t, 0.0) for t in query_vector)
            if score > 0:
                scored.append((score, chunk))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [
            {
                "document_id": chunk["document_id"],
                "filename": chunk["filename"],
                "chunk_id": chunk["id"],
                "position": chunk["position"],
                "score": round(score, 4),
                "excerpt": chunk["text"][:500],
            }
            for score, chunk in scored[:limit]
        ]

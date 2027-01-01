from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from typing import Any

_TOKEN_RE = re.compile(r"[\w\u0600-\u06FF]+", re.UNICODE)
_SENTENCE_RE = re.compile(r"[^.!؟?\n]+[.!؟?]?", re.UNICODE)

_STOP_WORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "is", "are", "what", "how",
    "في", "من", "إلى", "على", "أن", "إن", "ما", "هو", "هي", "هل", "مع", "عن",
    "هذا", "هذه", "ذلك", "التي", "الذي", "كان", "يكون", "لدى", "بين", "بعد",
}


def normalize_text(text: str) -> str:
    """Normalize Arabic spelling variants so search is forgiving."""
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[\u064B-\u0652\u0670\u0640]", "", text)  # diacritics, tatweel
    replacements = {
        "إ": "ا", "أ": "ا", "آ": "ا", "ٱ": "ا",
        "ى": "ي", "ئ": "ي", "ؤ": "و", "ة": "ه",
    }
    for source, target in replacements.items():
        text = text.replace(source, target)
    return text.lower()


def tokenize(text: str) -> list[str]:
    normalized = normalize_text(text)
    return [t for t in _TOKEN_RE.findall(normalized) if t not in _STOP_WORDS and len(t) > 1]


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
    """Hybrid TF-IDF + keyword/phrase search over document chunks."""

    def __init__(self, chunks: list[dict[str, Any]]):
        self.chunks = chunks
        self._tf: list[Counter[str]] = []
        self._normalized: list[str] = []
        document_frequency: Counter[str] = Counter()
        for chunk in chunks:
            counts = Counter(tokenize(chunk["text"]))
            self._tf.append(counts)
            self._normalized.append(normalize_text(chunk["text"]))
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
        query_terms = tokenize(query)
        if not query_terms:
            return []
        query_vector = self._vectorize(Counter(query_terms))
        normalized_query = normalize_text(query).strip()
        scored: list[tuple[float, dict[str, Any]]] = []
        for chunk, vector, counts, normalized in zip(
            self.chunks, self._vectors, self._tf, self._normalized
        ):
            tfidf = sum(query_vector[t] * vector.get(t, 0.0) for t in query_vector)
            coverage = sum(1 for term in set(query_terms) if counts.get(term)) / len(
                set(query_terms)
            )
            phrase_bonus = 0.25 if normalized_query and normalized_query in normalized else 0.0
            score = tfidf + (0.35 * coverage) + phrase_bonus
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
                "excerpt": chunk["text"][:700],
            }
            for score, chunk in scored[:limit]
        ]


def split_sentences(text: str) -> list[str]:
    sentences = []
    for match in _SENTENCE_RE.finditer(text):
        sentence = " ".join(match.group(0).split()).strip(" -•\t")
        if len(sentence) >= 25:
            sentences.append(sentence)
    return sentences


def extractive_summary(text: str, max_sentences: int = 5) -> str:
    """Frequency-based extractive summary; honest, local, no model needed."""
    sentences = split_sentences(text)
    if not sentences:
        return " ".join(text.split())[:600]
    if len(sentences) <= max_sentences:
        return "\n".join(f"- {sentence}" for sentence in sentences)
    frequencies = Counter(tokenize(text))
    scored = []
    for index, sentence in enumerate(sentences):
        terms = tokenize(sentence)
        score = sum(frequencies[t] for t in set(terms)) / max(len(terms), 1)
        # Slight preference for earlier sentences, where documents state intent.
        score *= 1.0 + max(0.0, (10 - index)) * 0.01
        scored.append((score, index, sentence))
    chosen = sorted(scored, reverse=True)[:max_sentences]
    chosen.sort(key=lambda item: item[1])
    return "\n".join(f"- {sentence}" for _, _, sentence in chosen)


def compare_documents(documents: list[tuple[str, str]]) -> str:
    """Extractive comparison: summary, shared terms, and distinctive terms."""
    if len(documents) < 2:
        return extractive_summary(documents[0][1]) if documents else ""
    term_sets = [set(tokenize(text)) for _, text in documents]
    shared = set.intersection(*term_sets)
    # Keep the most frequent shared terms for readability.
    all_counts = Counter()
    for _, text in documents:
        all_counts.update(tokenize(text))
    shared_terms = sorted(shared, key=lambda t: all_counts[t], reverse=True)[:12]

    lines = ["## مقارنة المستندات", ""]
    for (filename, text), terms in zip(documents, term_sets):
        distinctive = sorted(
            terms - set.union(*(s for s in term_sets if s is not terms)),
            key=lambda t: Counter(tokenize(text))[t],
            reverse=True,
        )[:10]
        lines.extend(
            [
                f"### {filename}",
                extractive_summary(text, max_sentences=3),
                f"**مصطلحات مميزة:** {', '.join(distinctive) if distinctive else '—'}",
                "",
            ]
        )
    lines.append(
        f"**نقاط مشتركة (مصطلحات متكررة في الكل):** "
        f"{', '.join(shared_terms) if shared_terms else 'لا توجد مصطلحات مشتركة واضحة'}"
    )
    lines.append("")
    lines.append(
        "_هذه مقارنة استخراجية محلية مبنية على النصوص نفسها، وليست تحليلًا من نموذج خارجي._"
    )
    return "\n".join(lines)

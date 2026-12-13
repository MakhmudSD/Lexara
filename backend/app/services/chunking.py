"""Text chunking for document ingestion."""

from __future__ import annotations

import re

from app.core.exceptions import AppError


def chunk_text(
    text: str,
    chunk_size: int = 500,
    overlap: int = 100,
) -> list[str]:
    """Split text into sentence-aware chunks."""
    if chunk_size <= 0:
        raise AppError(400, "invalid_chunk_size", "Chunk size must be greater than zero.")
    if overlap < 0 or overlap >= chunk_size:
        raise AppError(
            400,
            "invalid_chunk_overlap",
            "Chunk overlap must be zero or a positive value smaller than chunk size.",
        )

    normalized = text.strip()
    if not normalized:
        return []

    sentences = re.split(r"(?<=[.!?])\s+", normalized)
    sentences = [sentence.strip() for sentence in sentences if sentence.strip()]

    if not sentences:
        return []

    chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    for sentence in sentences:
        sentence_len = len(sentence)
        if sentence_len > chunk_size:
            if current:
                chunks.append(" ".join(current))
                current = []
                current_len = 0
            step = chunk_size - overlap
            for start in range(0, sentence_len, step):
                end = start + chunk_size
                chunks.append(sentence[start:end])
                if end >= sentence_len:
                    break
            continue

        if current and current_len + 1 + sentence_len > chunk_size:
            chunks.append(" ".join(current))

            overlap_sentences: list[str] = []
            overlap_len = 0
            for current_sentence in reversed(current):
                current_sentence_len = len(current_sentence)
                separator = int(bool(overlap_sentences))
                next_len = overlap_len + separator + current_sentence_len
                if next_len <= overlap and next_len + 1 + sentence_len <= chunk_size:
                    overlap_sentences.insert(0, current_sentence)
                    overlap_len = next_len
                else:
                    break

            current = overlap_sentences
            current_len = overlap_len

        current_len += sentence_len + int(bool(current))
        current.append(sentence)

    if current:
        chunks.append(" ".join(current))

    return chunks

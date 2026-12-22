"""Embedding generation via OpenAI API (text-embedding-3-small)."""

from __future__ import annotations

import hashlib
import logging

import openai

from app.core.cache import get_embedding_cache
from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.provider_errors import map_provider_error
from app.core.provider_clients import provider_client

OPENAI_EMBEDDING_MODEL = "text-embedding-3-small"
logger = logging.getLogger(__name__)


def _get_model(model_name: str = OPENAI_EMBEDDING_MODEL) -> str:
    """No-op shim kept for startup warmup compatibility — returns model name."""
    return model_name


def _embed_via_openai(texts: list[str], settings: Settings) -> list[list[float]]:
    if not settings.openai_api_key:
        raise AppError(
            500,
            "openai_not_configured",
            "OPENAI_API_KEY is required for embeddings.",
        )
    client = provider_client(settings.openai_api_key)
    try:
        response = client.embeddings.create(
            model=settings.embedding_model,
            input=texts,
            dimensions=settings.embedding_dimension,
            encoding_format="float",
        )
    except openai.APIError as exc:
        raise map_provider_error(exc) from None
    items = response.data
    if len(texts) > 1 and len(items) == len(texts) and any(item.index is None for item in items):
        # A provider without indices cannot identify reordered batch results.
        return [_embed_via_openai([text], settings)[0] for text in texts]
    items = sorted(items, key=lambda item: item.index if item.index is not None else -1)
    if len(items) != len(texts) or any(
        (item.index is not None and item.index != index)
        or len(item.embedding) != settings.embedding_dimension
        for index, item in enumerate(items)
    ):
        logger.error(
            "invalid_embedding_response model=%s expected_count=%d expected_dimension=%d "
            "returned_count=%d indices=%s dimensions=%s",
            settings.embedding_model,
            len(texts),
            settings.embedding_dimension,
            len(items),
            [item.index for item in items],
            [len(item.embedding) for item in items],
        )
        raise AppError(502, "invalid_embedding_response", "The embedding provider returned invalid vectors.")
    return [item.embedding for item in items]


# A batch's UTF-8 byte count bounds its byte-level token count.
_MAX_BATCH_BYTES = 250_000
_MAX_BATCH_INPUTS = 100


def embed_texts(texts: list[str], settings: Settings) -> list[list[float]]:
    """Generate embeddings for a batch of text chunks (document-side).

    Splits into multiple requests when the combined text would exceed
    OpenAI's per-request token cap — a single large document (many chunks)
    used to be sent as one request and fail outright once its total size
    passed that cap.
    """
    if not texts:
        return []

    embeddings: list[list[float]] = []
    current: list[str] = []
    current_bytes = 0
    for text in texts:
        text_bytes = len(text.encode("utf-8"))
        if current and (
            current_bytes + text_bytes > _MAX_BATCH_BYTES or len(current) >= _MAX_BATCH_INPUTS
        ):
            embeddings.extend(_embed_via_openai(current, settings))
            current = []
            current_bytes = 0
        current.append(text)
        current_bytes += text_bytes
    if current:
        embeddings.extend(_embed_via_openai(current, settings))
    return embeddings


def embed_query(question: str, settings: Settings) -> list[float]:
    """Generate a single embedding for a user question (query-side)."""
    cache = get_embedding_cache()
    key = f"emb:{settings.embedding_model}:{settings.embedding_dimension}:{hashlib.sha256(question.encode()).hexdigest()}"
    cached = cache.get(key)
    if cached is not None:
        return cached
    result = _embed_via_openai([question], settings)[0]
    cache.set(key, result)
    return result

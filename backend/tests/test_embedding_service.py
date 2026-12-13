from unittest.mock import patch

import httpx
import openai
import pytest

from app.core.config import Settings
from app.core.exceptions import AppError
from app.services.embedding_service import _embed_via_openai


def test_requests_numeric_vectors_and_preserves_input_order():
    settings = Settings(openai_api_key="test-key", embedding_dimension=2)
    requests = []

    def respond(request):
        import json

        requests.append(json.loads(request.content))
        return httpx.Response(200, json={
            "object": "list",
            "model": settings.embedding_model,
            "data": [
                {"object": "embedding", "index": 1, "embedding": [0.0, 1.0]},
                {"object": "embedding", "index": 0, "embedding": [1.0, 0.0]},
            ],
            "usage": {"prompt_tokens": 2, "total_tokens": 2},
        })

    with openai.OpenAI(
        api_key="test-key",
        http_client=httpx.Client(transport=httpx.MockTransport(respond)),
    ) as client, patch("app.services.embedding_service.openai.OpenAI", return_value=client):
        result = _embed_via_openai(["first", "second"], settings)

    assert requests[0]["encoding_format"] == "float"
    assert result == [[1.0, 0.0], [0.0, 1.0]]


def test_invalid_vector_dimensions_are_logged_without_document_text(caplog):
    settings = Settings(openai_api_key="test-key", embedding_dimension=2)
    client = openai.types.CreateEmbeddingResponse(
        object="list",
        model=settings.embedding_model,
        data=[openai.types.Embedding(object="embedding", index=0, embedding=[1.0])],
        usage={"prompt_tokens": 1, "total_tokens": 1},
    )
    with patch("app.services.embedding_service.openai.OpenAI") as factory:
        factory.return_value.embeddings.create.return_value = client
        with pytest.raises(AppError, match="invalid vectors"):
            _embed_via_openai(["private document content"], settings)

    assert "expected_dimension=2" in caplog.text
    assert "dimensions=[1]" in caplog.text
    assert "private document content" not in caplog.text

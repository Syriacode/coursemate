import json

import httpx
import pytest

from coursemate.embeddings import BedrockEmbedder, FakeEmbedder, OllamaEmbedder, cosine
from coursemate.llm import LLMError


def embedder_with(handler, dim=3):
    http = httpx.Client(base_url="http://ollama.test", transport=httpx.MockTransport(handler))
    return OllamaEmbedder(dim=dim, http=http)


def test_documents_and_queries_get_different_prefixes():
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        return httpx.Response(200, json={"embeddings": [[0.1, 0.2, 0.3]] * len(body["input"])})

    embedder = embedder_with(handler)
    embedder.embed_documents(["a", "b"])
    embedder.embed_query("c")

    assert bodies[0] == {
        "model": "nomic-embed-text",
        "input": ["search_document: a", "search_document: b"],
    }
    assert bodies[1]["input"] == ["search_query: c"]


def test_wrong_dimension_is_an_error():
    def handler(request):
        return httpx.Response(200, json={"embeddings": [[0.1, 0.2]]})

    with pytest.raises(LLMError, match="2 dimensions"):
        embedder_with(handler).embed_query("c")


def test_connection_error_becomes_llm_error():
    def handler(request):
        raise httpx.ConnectError("connection refused")

    with pytest.raises(LLMError):
        embedder_with(handler).embed_query("c")


def test_fake_embedder_puts_related_text_closer():
    embedder = FakeEmbedder()
    query = embedder.embed_query("late penalty for projects")
    related, unrelated = embedder.embed_documents(
        [
            "projects lose 10% per day late: the late penalty",
            "binary search trees keep keys in sorted order",
        ]
    )

    assert cosine(query, related) > cosine(query, unrelated)


def test_cosine():
    assert cosine([1.0, 0.0], [2.0, 0.0]) == pytest.approx(1.0)
    assert cosine([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)
    assert cosine([1.0, 0.0], [-1.0, 0.0]) == pytest.approx(-1.0)


def bedrock_with(handler, dim=3):
    http = httpx.Client(base_url="http://bedrock.test", transport=httpx.MockTransport(handler))
    return BedrockEmbedder(dim=dim, api_key="test-key", http=http)


def test_bedrock_sends_one_request_per_text():
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"embedding": [0.1, 0.2, 0.3]})

    vectors = bedrock_with(handler).embed_documents(["a", "b"])

    assert vectors == [[0.1, 0.2, 0.3]] * 2
    # raw_path is what goes on the wire; .path would show the ":" decoded again
    path = b"/model/amazon.titan-embed-text-v2%3A0/invoke"
    assert [r.url.raw_path for r in requests] == [path, path]
    assert [json.loads(r.content) for r in requests] == [
        {"inputText": "a", "dimensions": 3, "normalize": True},
        {"inputText": "b", "dimensions": 3, "normalize": True},
    ]
    assert requests[0].headers["Authorization"] == "Bearer test-key"


def test_bedrock_wrong_dimension_is_an_error():
    def handler(request):
        return httpx.Response(200, json={"embedding": [0.1, 0.2]})

    with pytest.raises(LLMError, match="2 dimensions"):
        bedrock_with(handler).embed_query("c")


def test_bedrock_http_error_shows_the_status():
    def handler(request):
        return httpx.Response(403, json={"message": "access denied"})

    with pytest.raises(LLMError, match="HTTP 403"):
        bedrock_with(handler).embed_query("c")


def test_bedrock_without_a_key_refuses(monkeypatch):
    monkeypatch.delenv("AWS_BEARER_TOKEN_BEDROCK", raising=False)

    with pytest.raises(LLMError, match="bills every request"):
        BedrockEmbedder()

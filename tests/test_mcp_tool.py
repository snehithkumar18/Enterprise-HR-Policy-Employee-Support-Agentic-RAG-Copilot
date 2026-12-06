"""Unit tests for the `search_policy` MCP tool."""

from mcp_server import search_policy


def test_search_policy_local_kb_returns_relevant_chunks(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("PINECONE_API_KEY", raising=False)

    result = search_policy("annual leave days", top_k=2)
    assert result["mode"] == "local_kb"
    assert result["query"] == "annual leave days"
    assert len(result["results"]) >= 1
    assert any("20 days of paid annual leave" in r["content"] for r in result["results"])

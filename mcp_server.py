"""Minimal MCP server exposing `search_policy` for the HR Policy Copilot."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

try:
    from mcp.server.mcpserver import MCPServer
except ImportError:  # mcp < 2.0 fallback
    from mcp.server.fastmcp import FastMCP as MCPServer

from app.core.config import get_settings
from app.services.ingestion import chunk_documents, load_file

mcp = MCPServer("hr-policy-copilot")


def _search_local_kb(query: str, top_k: int) -> list[dict[str, Any]]:
    settings = get_settings()
    sample_dir = Path(settings.sample_kb_dir)
    docs = []
    for path in sorted(sample_dir.glob("*")):
        if path.is_file() and path.suffix.lower() in {".md", ".txt", ".pdf", ".docx"}:
            docs.extend(load_file(path))
    chunks = chunk_documents(docs)

    q_terms = {w.lower() for w in query.split() if len(w) > 2}
    scored = []
    for chunk in chunks:
        text_lower = chunk.page_content.lower()
        score = sum(1 for t in q_terms if t in text_lower)
        if score > 0:
            scored.append((score, chunk))
    scored.sort(key=lambda x: x[0], reverse=True)

    return [
        {
            "source": Path(c.metadata.get("source", "unknown")).name,
            "content": c.page_content,
        }
        for _, c in scored[:top_k]
    ]


@mcp.tool()
def search_policy(query: str, top_k: int = 4) -> dict[str, Any]:
    """Search enterprise HR policy documents for relevant passages.

    Uses Pinecone when OPENAI_API_KEY and PINECONE_API_KEY are configured,
    and falls back to local sample_kb search otherwise.
    """
    settings = get_settings()
    has_pinecone = bool(
        (settings.openai_api_key or os.getenv("OPENAI_API_KEY"))
        and (settings.pinecone_api_key or os.getenv("PINECONE_API_KEY"))
    )
    if has_pinecone:
        from app.rag.vectorstore import get_vectorstore

        docs = get_vectorstore().similarity_search(query, k=top_k)
        return {
            "query": query,
            "mode": "pinecone",
            "results": [
                {
                    "source": Path(d.metadata.get("source", "unknown")).name,
                    "content": d.page_content,
                }
                for d in docs
            ],
        }

    return {
        "query": query,
        "mode": "local_kb",
        "results": _search_local_kb(query, top_k=top_k),
    }


if __name__ == "__main__":
    mcp.run()

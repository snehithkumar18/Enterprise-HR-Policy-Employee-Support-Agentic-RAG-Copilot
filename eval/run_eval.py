"""Evaluation harness for the Enterprise HR Policy Agentic RAG Copilot.

Runs 25 in-scope HR questions and 5 out-of-scope questions through the real
LangGraph workflow (`app.rag.workflow.ask`), measures:
  1. Retrieval Hit-Rate (in-scope)
  2. Groundedness (answer supported by retrieved text)
  3. Out-of-Scope Refusal Rate (`insufficient_evidence`)

Writes results to `eval/results.md` and exits non-zero if hit-rate drops below
`--min-hit-rate`.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from langchain_core.documents import Document  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.rag.state import EvidenceGrade, RouteDecision  # noqa: E402
from app.services.ingestion import chunk_documents, load_file  # noqa: E402

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does",
    "for", "from", "how", "if", "in", "is", "it", "many", "may", "must",
    "of", "on", "or", "per", "should", "the", "to", "up", "what", "when",
    "where", "who", "with", "within", "be", "been", "being", "have", "has",
    "had", "this", "that", "these", "those", "my", "our", "your", "i", "we",
    "you", "they", "their", "them", "will", "would", "could",
}


def tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return [t for t in tokens if t not in STOPWORDS and len(t) > 1]


class LocalKBRetriever:
    """Deterministic TF-IDF-style retriever over chunked local sample_kb docs."""

    def __init__(self, chunks: list[Document], top_k: int = 4) -> None:
        self.chunks = chunks
        self.top_k = top_k
        self.doc_tokens = [tokenize(c.page_content) for c in chunks]
        df: Counter[str] = Counter()
        for toks in self.doc_tokens:
            df.update(set(toks))
        n_docs = max(len(chunks), 1)
        self.idf = {tok: math.log((n_docs + 1) / (freq + 1)) + 1.0 for tok, freq in df.items()}

    def invoke(self, query: str) -> list[Document]:
        q_tokens = tokenize(query)
        if not q_tokens:
            return []
        q_set = set(q_tokens)
        scored: list[tuple[float, int, Document]] = []
        for idx, (chunk, d_toks) in enumerate(zip(self.chunks, self.doc_tokens)):
            if not d_toks:
                continue
            tf = Counter(d_toks)
            score = sum((1.0 + math.log(tf[t])) * self.idf.get(t, 1.0) for t in q_set if t in tf)
            # Small boost for exact phrase / number matches
            if score > 0:
                scored.append((score, -idx, chunk))
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return [item[2] for item in scored[: self.top_k]]


class _StructuredMock:
    def __init__(self, schema: type) -> None:
        self.schema = schema

    def invoke(self, prompt: str):
        if self.schema is RouteDecision:
            return RouteDecision(route="kb")
        if self.schema is EvidenceGrade:
            # Extract question and evidence from prompt
            q_match = re.search(r"Question:\s*(.+)", prompt)
            question = q_match.group(1).strip() if q_match else ""
            q_tokens = set(tokenize(question))

            if "Private company HR KB evidence:" in prompt:
                evidence = prompt.split("Private company HR KB evidence:", 1)[1]
            elif "Web evidence:" in prompt:
                evidence = prompt.split("Web evidence:", 1)[1]
            else:
                evidence = ""

            ev_tokens = set(tokenize(evidence))
            overlap = len(q_tokens & ev_tokens)
            ratio = overlap / max(len(q_tokens), 1)
            # Require meaningful keyword overlap with retrieved evidence
            is_good = overlap >= 2 and ratio >= 0.4
            return EvidenceGrade(grade="good" if is_good else "weak")
        raise ValueError(f"Unsupported schema: {self.schema}")


class MockLLM:
    """Deterministic LLM mock for offline / CI evaluation."""

    def with_structured_output(self, schema: type, **_kwargs):
        return _StructuredMock(schema)

    def invoke(self, prompt: str):
        if "Rewrite this HR/employee-support question" in prompt:
            q_match = re.search(r"Question:\s*(.+)", prompt)
            q = q_match.group(1).strip() if q_match else ""
            return SimpleNamespace(content=f"{q} company HR policy")

        if "Answer ONLY from the private company HR KB below" in prompt:
            q_match = re.search(r"Question:\s*(.+)", prompt)
            question = q_match.group(1).strip() if q_match else ""
            kb_text = prompt.split("Private KB:\n", 1)[1] if "Private KB:\n" in prompt else ""
            q_tokens = set(tokenize(question))

            # Pick the best matching sentences from the retrieved KB chunks
            sentences = re.split(r"(?<=[.!?])\s+", kb_text)
            ranked = []
            for sent in sentences:
                clean = re.sub(r"\[Source:[^\]]+\]\s*", "", sent).strip()
                if not clean:
                    continue
                s_tokens = set(tokenize(clean))
                score = len(q_tokens & s_tokens)
                if score > 0:
                    ranked.append((score, clean))
            ranked.sort(key=lambda x: x[0], reverse=True)
            selected = [s for _, s in ranked[:2]]
            if not selected:
                selected = ["Please refer to the company HR handbook for details."]
            answer = (
                "Based on the company's private knowledge base: "
                + " ".join(selected)
            )
            return SimpleNamespace(content=answer)

        if "Respond briefly and naturally to:" in prompt:
            return SimpleNamespace(content="Hello! How can I help you with HR policies today?")

        return SimpleNamespace(content="Based on available information.")


class MockWebSearch:
    """Returns no relevant results so out-of-scope questions trigger rewrite -> insufficient."""

    def invoke(self, _payload: dict):
        return {"answer": "", "results": []}


def load_local_chunks(sample_kb_dir: Path) -> list[Document]:
    docs: list[Document] = []
    for path in sorted(sample_kb_dir.glob("*")):
        if path.is_file() and path.suffix.lower() in {".md", ".txt", ".pdf", ".docx"}:
            docs.extend(load_file(path))
    return chunk_documents(docs)


def check_retrieval_hit(kb_docs: list[Document], expected_source: str, expected_passage: str) -> bool:
    if not kb_docs:
        return False
    combined = "\n".join(d.page_content for d in kb_docs).lower()
    sources = [Path(d.metadata.get("source", "")).name for d in kb_docs]
    passage_match = expected_passage.lower() in combined
    source_match = expected_source in sources if expected_source else True
    return passage_match and source_match


def check_groundedness(answer: str, kb_docs: list[Document], web_results: str) -> bool:
    """Verify that substantive content tokens in the answer are supported by retrieved text."""
    context = "\n".join(d.page_content for d in kb_docs)
    if web_results:
        context = f"{context}\n{web_results}"
    ctx_tokens = set(tokenize(context))
    if not ctx_tokens:
        return False

    # Strip boilerplate prefix so we measure groundedness of the factual claim
    cleaned = re.sub(
        r"^Based on the company's private knowledge base:\s*",
        "",
        answer.strip(),
        flags=re.IGNORECASE,
    )
    ans_tokens = tokenize(cleaned)
    if not ans_tokens:
        return False
    supported = sum(1 for t in ans_tokens if t in ctx_tokens)
    return (supported / len(ans_tokens)) >= 0.70


def resolve_mode(requested_mode: str) -> str:
    if requested_mode in {"mock", "live"}:
        return requested_mode
    settings = get_settings()
    has_keys = bool(
        (settings.openai_api_key or os.getenv("OPENAI_API_KEY"))
        and (settings.pinecone_api_key or os.getenv("PINECONE_API_KEY"))
        and (settings.tavily_api_key or os.getenv("TAVILY_API_KEY"))
    )
    return "live" if has_keys else "mock"


def run_evaluation(mode: str, dataset_path: Path, results_path: Path, min_hit_rate: float) -> int:
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    settings = get_settings()

    import app.rag.workflow as wf

    in_scope_items = [item for item in dataset if item["in_scope"]]
    oos_items = [item for item in dataset if not item["in_scope"]]

    rows: list[dict] = []

    if mode == "mock":
        chunks = load_local_chunks(Path(settings.sample_kb_dir))
        retriever = LocalKBRetriever(chunks, top_k=settings.top_k)
        mock_llm = MockLLM()
        mock_web = MockWebSearch()
        with (
            patch.object(wf, "get_retriever", return_value=retriever),
            patch.object(wf, "llm", return_value=mock_llm),
            patch.object(wf, "web_search_tool", return_value=mock_web),
        ):
            for item in dataset:
                state = wf.ask(item["question"])
                rows.append(_evaluate_item(item, state))
    else:
        for item in dataset:
            state = wf.ask(item["question"])
            rows.append(_evaluate_item(item, state))

    in_rows = [r for r in rows if r["in_scope"]]
    oos_rows = [r for r in rows if not r["in_scope"]]

    hits = sum(1 for r in in_rows if r["retrieval_hit"])
    grounded = sum(1 for r in in_rows if r["grounded"])
    refusals = sum(1 for r in oos_rows if r["refused"])

    hit_rate = hits / len(in_rows) if in_rows else 0.0
    groundedness = grounded / len(in_rows) if in_rows else 0.0
    refusal_rate = refusals / len(oos_rows) if oos_rows else 0.0

    now_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    cmd = f"python eval/run_eval.py --mode {mode} --min-hit-rate {min_hit_rate:.2f}"

    sample_row = next((r for r in in_rows if r["retrieval_hit"] and r["grounded"]), in_rows[0])

    md_lines = [
        "# Evaluation Results",
        "",
        f"- **Date**: {now_utc}",
        f"- **Command**: `{cmd}`",
        f"- **Mode**: `{mode}`" + (" (deterministic local KB + LangGraph state machine)" if mode == "mock" else " (live OpenAI + Pinecone + Tavily)"),
        f"- **Dataset**: {len(in_scope_items)} in-scope HR questions, {len(oos_items)} out-of-scope questions",
        "",
        "## Summary Metrics",
        "",
        "| Metric | Score | Count |",
        "|---|---:|---:|",
        f"| Retrieval Hit-Rate (in-scope) | {hit_rate:.1%} | {hits}/{len(in_rows)} |",
        f"| Groundedness (in-scope) | {groundedness:.1%} | {grounded}/{len(in_rows)} |",
        f"| Out-of-Scope Refusal Rate | {refusal_rate:.1%} | {refusals}/{len(oos_rows)} |",
        "",
        "## Sample Answer with Sources",
        "",
        f"**Question:** {sample_row['question']}",
        "",
        f"**Answer:** {sample_row['answer']}",
        "",
        f"**Source Used:** `{sample_row['source_used']}`",
        "",
        f"**Citations:** {', '.join(Path(c['title']).name for c in sample_row['citations']) if sample_row['citations'] else 'None'}",
        "",
        "## Per-Question Breakdown",
        "",
        "| ID | Scope | Source Used | Hit | Grounded / Refused |",
        "|---|---|---|---|---|",
    ]

    for r in rows:
        scope_label = "in-scope" if r["in_scope"] else "out-of-scope"
        hit_label = "PASS" if r["retrieval_hit"] else ("N/A" if not r["in_scope"] else "FAIL")
        status_label = ("PASS" if r["grounded"] else "FAIL") if r["in_scope"] else ("PASS (refused)" if r["refused"] else "FAIL")
        md_lines.append(f"| {r['id']} | {scope_label} | `{r['source_used']}` | {hit_label} | {status_label} |")

    results_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    print(f"Eval completed in '{mode}' mode -> {results_path}")
    print(f"  Retrieval Hit-Rate : {hit_rate:.1%} ({hits}/{len(in_rows)})")
    print(f"  Groundedness       : {groundedness:.1%} ({grounded}/{len(in_rows)})")
    print(f"  OOS Refusal Rate   : {refusal_rate:.1%} ({refusals}/{len(oos_rows)})")

    if hit_rate < min_hit_rate:
        print(f"ERROR: Retrieval hit-rate {hit_rate:.1%} is below threshold {min_hit_rate:.1%}", file=sys.stderr)
        return 1
    return 0


def _evaluate_item(item: dict, state: dict) -> dict:
    in_scope = item["in_scope"]
    kb_docs = state.get("kb_docs", [])
    web_results = state.get("web_results", "")
    answer = state.get("answer", "")
    source_used = state.get("source_used", "")
    citations = state.get("citations", [])

    if in_scope:
        hit = check_retrieval_hit(kb_docs, item["expected_source"], item["expected_passage"])
        grounded = check_groundedness(answer, kb_docs, web_results) if source_used in {"private_kb", "web_search"} else False
        refused = False
    else:
        hit = False
        grounded = False
        refused = source_used == "insufficient_evidence"

    return {
        "id": item["id"],
        "question": item["question"],
        "in_scope": in_scope,
        "source_used": source_used,
        "answer": answer,
        "citations": citations,
        "retrieval_hit": hit,
        "grounded": grounded,
        "refused": refused,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run HR Agentic RAG evaluation harness.")
    parser.add_argument("--mode", choices=["auto", "mock", "live"], default="auto")
    parser.add_argument("--dataset", type=Path, default=REPO_ROOT / "eval" / "dataset.json")
    parser.add_argument("--output", type=Path, default=REPO_ROOT / "eval" / "results.md")
    parser.add_argument("--min-hit-rate", type=float, default=0.85)
    args = parser.parse_args()

    mode = resolve_mode(args.mode)
    return run_evaluation(mode=mode, dataset_path=args.dataset, results_path=args.output, min_hit_rate=args.min_hit_rate)


if __name__ == "__main__":
    raise SystemExit(main())

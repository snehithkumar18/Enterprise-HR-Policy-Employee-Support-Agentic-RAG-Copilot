"""Unit tests for the LangGraph router and evidence grader nodes."""

from unittest.mock import MagicMock, patch
from langchain_core.documents import Document

from app.rag.state import EvidenceGrade, RouteDecision
from app.rag.workflow import (
    after_kb,
    after_web,
    grade_kb,
    grade_web,
    route_after_router,
    route_question,
)


def _base_state(**overrides):
    state = {
        "question": "How many annual leave days do employees receive?",
        "current_query": "How many annual leave days do employees receive?",
        "kb_docs": [],
        "web_results": "",
        "kb_grade": "",
        "web_grade": "",
        "answer": "",
        "source_used": "",
        "retry_count": 0,
        "trace": [],
        "citations": [],
    }
    state.update(overrides)
    return state


def test_route_question_kb():
    mock_structured = MagicMock()
    mock_structured.invoke.return_value = RouteDecision(route="kb")
    mock_llm = MagicMock()
    mock_llm.with_structured_output.return_value = mock_structured

    with patch("app.rag.workflow.llm", return_value=mock_llm):
        result = route_question(_base_state(question="What is the remote work policy?"))

    assert result["source_used"] == "kb"
    assert result["trace"] == ["Router → KB"]
    assert route_after_router(_base_state(source_used=result["source_used"])) == "retrieve_kb"


def test_route_question_direct():
    mock_structured = MagicMock()
    mock_structured.invoke.return_value = RouteDecision(route="direct")
    mock_llm = MagicMock()
    mock_llm.with_structured_output.return_value = mock_structured

    with patch("app.rag.workflow.llm", return_value=mock_llm):
        result = route_question(_base_state(question="Hello, thanks!"))

    assert result["source_used"] == "direct"
    assert result["trace"] == ["Router → DIRECT"]
    assert route_after_router(_base_state(source_used=result["source_used"])) == "direct_answer"


def test_grade_kb_good():
    mock_structured = MagicMock()
    mock_structured.invoke.return_value = EvidenceGrade(grade="good")
    mock_llm = MagicMock()
    mock_llm.with_structured_output.return_value = mock_structured

    docs = [Document(page_content="Full-time employees receive 20 days of paid annual leave.", metadata={"source": "company_hr_handbook.md"})]
    with patch("app.rag.workflow.llm", return_value=mock_llm):
        result = grade_kb(_base_state(kb_docs=docs))

    assert result["kb_grade"] == "good"
    assert result["trace"] == ["KB evidence grade → GOOD"]
    assert after_kb(_base_state(kb_grade=result["kb_grade"])) == "generate_from_kb"


def test_grade_kb_weak_triggers_web_search():
    mock_structured = MagicMock()
    mock_structured.invoke.return_value = EvidenceGrade(grade="weak")
    mock_llm = MagicMock()
    mock_llm.with_structured_output.return_value = mock_structured

    with patch("app.rag.workflow.llm", return_value=mock_llm):
        result = grade_kb(_base_state(kb_docs=[]))

    assert result["kb_grade"] == "weak"
    assert result["trace"] == ["KB evidence grade → WEAK"]
    assert after_kb(_base_state(kb_grade=result["kb_grade"])) == "search_web"


def test_grade_web_good_and_retry_edges():
    mock_structured = MagicMock()
    mock_structured.invoke.return_value = EvidenceGrade(grade="good")
    mock_llm = MagicMock()
    mock_llm.with_structured_output.return_value = mock_structured

    with patch("app.rag.workflow.llm", return_value=mock_llm):
        result = grade_web(_base_state(web_results="Public holiday rules..."))

    assert result["web_grade"] == "good"
    assert result["trace"] == ["Web evidence grade → GOOD"]
    assert after_web(_base_state(web_grade="good", retry_count=0)) == "generate_from_web"


def test_after_web_weak_retries_then_insufficient():
    assert after_web(_base_state(web_grade="weak", retry_count=0)) == "rewrite_query"
    assert after_web(_base_state(web_grade="weak", retry_count=1)) == "insufficient"

import logging
import uuid
from typing import Literal
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_tavily import TavilySearch
from langgraph.graph import StateGraph, START, END
from app.core.config import get_settings
from app.core.database import get_checkpointer
from app.rag.state import AgentState, RouteDecision, EvidenceGrade
from app.rag.vectorestore import get_retriever, add_document
from app.prompts.system_prompts import (
    ROUTE_DECISION_PROMPT,
    KB_GRADE_PROMPT,
    WEB_GRADE_PROMPT,
    REWRITE_QUERY_PROMPT,
    KB_SYSTEM_PROMPT,
    WEB_SYSTEM_PROMPT,
    DIRECT_ANSWER_PROMPT
)

logger = logging.getLogger(__name__)
settings = get_settings()

_llm = None
_web_search = None


def llm():
    global _llm
    if _llm is None:
        if not settings.gemini_api_key:
            raise RuntimeError("Google API key is not set")
        _llm = ChatGoogleGenerativeAI(
            model=settings.gemini_model, api_key=settings.gemini_api_key, temperature=0
        )
    return _llm


def _text(response) -> str:
    """Gemini returns content as a list of parts; .text is always a plain string."""
    return str(response.text).strip()


MAX_WEB_CHARS = 1500


def add_trace(state: AgentState, message: str):
    return [*state.get("trace", []), message]


def web_search_tool():
    global _web_search
    if _web_search is None:
        if not settings.tavily_api_key:
            raise RuntimeError("Tavily API key is not set")
        _web_search = TavilySearch(
            tavily_api_key=settings.tavily_api_key,
            max_results=3,
            topic="general",
            include_answer=True,
        )
    return _web_search


def route_question(state: AgentState):
    question = state["question"]
    prompt = ROUTE_DECISION_PROMPT.format(question=question)

    try:
        router_llm = llm().with_structured_output(RouteDecision)
        route = router_llm.invoke(prompt).route
    except Exception:
        logger.exception("Router failed, defaulting to kb")
        route = "kb"

    return {
        "trace": add_trace(state, f"Router decision: {route.upper()}"),
        "source_used": route,
    }


def route_after_router(state: AgentState) -> Literal["retrieve_kb", "direct_answer"]:
    return "retrieve_kb" if state["source_used"] == "kb" else "direct_answer"


def retrieve_kb(state: AgentState):
    query = state["current_query"]
    docs = get_retriever().invoke(query)

    return {
        "kb_docs": docs,
        "trace": add_trace(state, f"Retrieved {len(docs)} KB documents"),
    }


def grade_kb(state: AgentState):
    docs = state.get("kb_docs", [])
    if not docs:
        return {
            "kb_grade": "weak",
            "trace": add_trace(state, "KB grade: WEAK (no documents retrieved)"),
        }

    context = "\n\n".join(
        f"Source: {doc.metadata.get('source', 'unknown')}\nContent: {doc.page_content}"
        for doc in docs
    )
    prompt = KB_GRADE_PROMPT.format(question=state["question"], context=context)

    try:
        grader_llm = llm().with_structured_output(EvidenceGrade)
        grade = grader_llm.invoke(prompt).grade
    except Exception:
        logger.exception("Grader failed, defaulting to weak")
        grade = "weak"

    return {
        "kb_grade": grade,
        "trace": add_trace(state, f"KB grade: {grade.upper()}"),
    }


def after_kb(state: AgentState) -> Literal["generate_from_kb", "search_web"]:
    return "generate_from_kb" if state.get("kb_grade") == "good" else "search_web"


def search_web(state: AgentState):
    query = state["current_query"]
    try:
        result = web_search_tool().invoke(query)
    except Exception:
        logger.exception("Web search failed")
        return {
            "web_results": "",
            "citations": [],
            "source_used": "web",
            "trace": add_trace(state, "Web search failed"),
        }

    lines, citations = [], []
    if isinstance(result, dict):
        if result.get("answer"):
            lines.append("Search answer: " + result["answer"])
        for item in result.get("results", []):
            title, url, content = (
                item.get("title", ""),
                item.get("url", ""),
                item.get("content", "")[:MAX_WEB_CHARS],
            )
            lines.append(
                f"Search result: Title: {title}, URL: {url}, Content: {content}"
            )
            citations.append({"title": title, "url": url, "type": "web"})
    else:
        lines.append("Search result: " + str(result)[:MAX_WEB_CHARS])
        citations.append({"title": "Unknown", "url": "Unknown", "type": "web"})

    return {
        "web_results": "\n\n".join(lines),
        "citations": citations,
        "source_used": "web",
        "trace": add_trace(state, f"Retrieved {len(citations)} web results"),
    }


def grade_web(state: AgentState):
    web_results = state.get("web_results", "")
    question = state.get("question", "")
    if not web_results:
        return {
            "web_grade": "weak",
            "trace": add_trace(state, "Web grade: WEAK (no web results)"),
        }

    prompt = WEB_GRADE_PROMPT.format(question=question, web_results=web_results)

    try:
        grader_llm = llm().with_structured_output(EvidenceGrade)
        grade = grader_llm.invoke(prompt).grade
    except Exception:
        logger.exception("Web grader failed, defaulting to weak")
        grade = "weak"

    return {
        "web_grade": grade,
        "trace": add_trace(state, f"Web grade: {grade.upper()}"),
    }
    
def after_web(state: AgentState) -> Literal["generate_from_web", "rewrite_query", "insufficient"]:
    if state.get("web_grade") == "good":
        return "generate_from_web"
    elif state.get("retry_count", 0) < settings.max_retries:
        return "rewrite_query"
    else:
        return "insufficient"
    
def rewrite_query(state: AgentState):
    question = state.get("question", "")
    previous_query = state.get("current_query", question)
    prompt = REWRITE_QUERY_PROMPT.format(
        question=question, previous_query=previous_query
    )

    try:
        rewritten_query = _text(llm().invoke(prompt)) or question
    except Exception:
        logger.exception("Query rewrite failed, defaulting to original question")
        rewritten_query = question

    return {
        "current_query": rewritten_query,
        "retry_count": state.get("retry_count", 0) + 1,
        "trace": add_trace(state, f"Rewritten query: {rewritten_query}"),
    }


def generate_from_kb(state: AgentState):
    question = state.get("question", "")
    docs = state.get("kb_docs", [])
    context = "\n\n".join(
        f"[Source: {doc.metadata.get('source', 'unknown')}] {doc.page_content}"
        for doc in docs
    )
    prompt = KB_SYSTEM_PROMPT.format(question=question, context=context)

    citations, seen = [], set()
    try:
        response = _text(llm().invoke(prompt))
        for doc in docs:
            source = doc.metadata.get("source", "unknown")
            if source not in seen:
                citations.append(
                    {"title": source.split("/")[-1], "url": "", "type": "private_kb"}
                )
                seen.add(source)
    except Exception:
        logger.exception("KB generation failed")
        response = "Failed to generate answer from KB."

    return {
        "answer": response,
        "citations": citations,
        "source_used": "private_kb",
        "trace": add_trace(state, "Generated answer from private KB"),
    }


def generate_from_web(state: AgentState):
    question = state.get("question", "")
    web_results = state.get("web_results", "")
    prompt = WEB_SYSTEM_PROMPT.format(question=question, web_results=web_results)

    try:
        response = _text(llm().invoke(prompt))
    except Exception:
        logger.exception("Web generation failed")
        response = "Failed to generate answer from web."

    return {
        "answer": response,
        "citations": state.get("citations", []),
        "source_used": "web",
        "trace": add_trace(state, "Generated answer from web"),
    }


def direct_answer(state: AgentState):
    question = state.get("question", "")
    prompt = DIRECT_ANSWER_PROMPT.format(question=question)
    try:
        response = _text(llm().invoke(prompt))
    except Exception:
        logger.exception("Direct answer generation failed")
        response = "Failed to generate direct answer."

    return {
        "answer": response,
        "citations": [],
        "source_used": "direct",
        "trace": add_trace(state, "Generated direct answer"),
    }


def insufficient(state: AgentState):
    response = (
        "I couldn't find enough reliable evidence in the company HR knowledge base "
        "or external search to answer confidently. Please contact the HR team or "
        "provide more details."
    )
    return {
        "answer": response,
        "citations": [],
        "source_used": "insufficient_evidence",
        "trace": add_trace(state, "Insufficient evidence"),
    }


_graph = None


def build_graph(checkpointer=None):
    graph = StateGraph(AgentState)
    
    for name, fn in {
        "route_question": route_question,
        "retrieve_kb": retrieve_kb,
        "grade_kb": grade_kb,
        "search_web": search_web,
        "grade_web": grade_web,
        "rewrite_query": rewrite_query,
        "generate_from_kb": generate_from_kb,
        "generate_from_web": generate_from_web,
        "direct_answer": direct_answer,
        "insufficient": insufficient,
    }.items():
        graph.add_node(name, fn)
        
    graph.add_edge(START, "route_question")
    graph.add_conditional_edges("route_question", route_after_router, {
        "retrieve_kb": "retrieve_kb",
        "direct_answer": "direct_answer",
    })
    graph.add_edge("retrieve_kb", "grade_kb")
    graph.add_conditional_edges("grade_kb", after_kb,{
        "generate_from_kb": "generate_from_kb",
        "search_web": "search_web"
    })
    graph.add_edge("search_web", "grade_web")
    graph.add_conditional_edges("grade_web", after_web,{
        "generate_from_web": "generate_from_web",
        "rewrite_query": "rewrite_query",
        "insufficient": "insufficient"
    })
    graph.add_edge("rewrite_query", "retrieve_kb")
    for node in ("generate_from_kb", "generate_from_web", "direct_answer", "insufficient"):
        graph.add_edge(node, END)

    return graph.compile(checkpointer=checkpointer)
    


def ask(question: str, thread_id: str | None = None) -> AgentState:
    initial_state: AgentState ={
           "question": question,
            "current_query": question,
            "retry_count": 0,
            "kb_docs": [],
            "kb_grade": None,
            "web_grade": None,
            "web_results": "",
            "answer": "",
            "citations": [],
            "trace": [],
            "source_used": None,

    }
    global _graph
    if _graph is None:
        _graph = build_graph(checkpointer=get_checkpointer())
    # A fresh thread per question: reusing a thread_id would restore old state.
    config = {"configurable": {"thread_id": thread_id or str(uuid.uuid4())}}
    return _graph.invoke(initial_state, config=config)

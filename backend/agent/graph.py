"""Compiled LangGraph workflow for Twiggy Genie with multi-turn memory."""

from __future__ import annotations

import uuid
from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from agent.nodes import execute_workflow, generate_response, load_profile, parse_intent
from agent.state import AgentState

_checkpointer = MemorySaver()


def _build_graph():
    builder = StateGraph(AgentState)
    builder.add_node("load_profile", load_profile)
    builder.add_node("parse_intent", parse_intent)
    builder.add_node("execute_workflow", execute_workflow)
    builder.add_node("generate_response", generate_response)

    builder.add_edge(START, "load_profile")
    builder.add_edge("load_profile", "parse_intent")
    builder.add_edge("parse_intent", "execute_workflow")
    builder.add_edge("execute_workflow", "generate_response")
    builder.add_edge("generate_response", END)

    return builder.compile(checkpointer=_checkpointer)


genie_graph = _build_graph()


def run_genie_turn(
    *,
    user_id: str,
    bearer_token: str,
    message: str,
    conversation_id: str | None = None,
) -> dict[str, Any]:
    """Execute one conversational turn through the LangGraph workflow."""
    conv_id = conversation_id or str(uuid.uuid4())
    config = {"configurable": {"thread_id": conv_id}}

    result = genie_graph.invoke(
        {
            "conversation_id": conv_id,
            "user_id": user_id,
            "bearer_token": bearer_token,
            "user_request": message,
        },
        config=config,
    )
    intent = result.get("intent")
    show_candidates = intent in ("search_food", "discover", "swap_item")
    return {
        "conversation_id": conv_id,
        "reply": result.get("assistant_reply", ""),
        "intent": intent,
        "language": result.get("language", "en"),
        "action": result.get("action"),
        "needs_clarification": bool(result.get("needs_clarification", False)),
        "used_llm": bool(result.get("used_llm", False)),
        "approval_state": result.get("approval_state", "none"),
        "confirmation_id": result.get("confirmation_id"),
        "requires_high_value_approval": bool(result.get("requires_high_value_approval", False)),
        "candidate_restaurants": result.get("candidate_restaurants", []) if show_candidates else [],
        "candidate_dishes": result.get("candidate_dishes", []) if show_candidates else [],
        "cart_summary": result.get("cart_summary"),
        "last_order_id": result.get("last_order_id"),
        "tool_trace": result.get("tool_trace", []),
    }

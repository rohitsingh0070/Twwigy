"""Authenticated Genie chat endpoint backed by LangGraph + MCP tools."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from agent.graph import run_genie_turn
from app.database.session import get_db
from app.models import Conversation, Message, User
from app.security import create_mcp_bearer_token, get_current_user

router = APIRouter(prefix="/api/chat", tags=["chat"])


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = None


class ChatResponse(BaseModel):
    conversation_id: str
    reply: str
    intent: str | None = None
    needs_clarification: bool = False
    used_llm: bool = False
    approval_state: str = "none"
    requires_high_value_approval: bool = False
    candidate_restaurants: list[dict[str, Any]] = Field(default_factory=list)
    candidate_dishes: list[dict[str, Any]] = Field(default_factory=list)
    cart_summary: dict[str, Any] | None = None
    last_order_id: str | None = None
    tool_trace: list[dict[str, Any]] = Field(default_factory=list)


@router.get("/conversations")
def list_conversations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    convs = db.scalars(
        select(Conversation)
        .where(Conversation.user_id == current_user.id)
        .order_by(Conversation.created_at.desc())
    ).all()
    return [{"id": c.id, "title": c.title, "created_at": c.created_at.isoformat()} for c in convs]


@router.get("/conversations/{conversation_id}/messages")
def get_conversation_messages(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    conv = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == current_user.id,
        )
    )
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    msgs = db.scalars(
        select(Message)
        .where(Message.conversation_id == conv.id)
        .order_by(Message.created_at.asc())
    ).all()
    return [
        {"id": m.id, "role": m.role, "content": m.content, "created_at": m.created_at.isoformat()}
        for m in msgs
    ]


@router.post("", response_model=ChatResponse)
def send_chat_message(
    payload: ChatRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatResponse:
    if payload.conversation_id:
        conv = db.scalar(
            select(Conversation).where(
                Conversation.id == payload.conversation_id,
                Conversation.user_id == current_user.id,
            )
        )
        if conv is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conversation not found.",
            )
    else:
        title = payload.message.strip()[:60] or "New Conversation"
        conv = Conversation(id=str(uuid.uuid4()), user_id=current_user.id, title=title)
        db.add(conv)
        db.commit()

    db.add(Message(conversation_id=conv.id, role="user", content=payload.message.strip()))
    db.commit()

    # Always pass a verified scoped token (never leak in response)
    bearer_token = create_mcp_bearer_token(current_user.id, is_eval=current_user.is_eval)
    result = run_genie_turn(
        user_id=current_user.id,
        bearer_token=bearer_token,
        message=payload.message.strip(),
        conversation_id=conv.id,
    )

    db.add(Message(conversation_id=conv.id, role="assistant", content=result["reply"]))
    db.commit()

    return ChatResponse(
        conversation_id=conv.id,
        reply=result["reply"],
        intent=result.get("intent"),
        needs_clarification=result.get("needs_clarification", False),
        used_llm=result.get("used_llm", False),
        approval_state=result.get("approval_state", "none"),
        requires_high_value_approval=result.get("requires_high_value_approval", False),
        candidate_restaurants=result.get("candidate_restaurants", []),
        candidate_dishes=result.get("candidate_dishes", []),
        cart_summary=result.get("cart_summary"),
        last_order_id=result.get("last_order_id"),
        tool_trace=result.get("tool_trace", []),
    )

"""Authenticated order preview, checkout, tracking, cancel & SSE endpoints."""

from __future__ import annotations

import json
from collections.abc import Iterator

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import User
from app.schemas.commerce import (
    CancelOrderRequest,
    OrderPreviewRequest,
    OrderPreviewResponse,
    OrderResponse,
    PlaceOrderRequest,
)
from app.security import get_current_user
from app.services import (
    CommerceError,
    cancel_order,
    list_orders,
    place_order,
    preview_order,
    track_order,
)
from app.simulator import simulate_order_lifecycle

router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.get("", response_model=list[OrderResponse])
def get_my_orders(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[OrderResponse]:
    return list_orders(db, user_id=current_user.id)


@router.post("/preview", response_model=OrderPreviewResponse)
def create_order_preview(
    payload: OrderPreviewRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderPreviewResponse:
    try:
        return preview_order(
            db,
            user_id=current_user.id,
            cart_id=payload.cart_id if payload else None,
        )
    except CommerceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("", response_model=OrderResponse)
def submit_order(
    payload: PlaceOrderRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderResponse:
    try:
        order = place_order(
            db,
            user_id=current_user.id,
            confirmation_id=payload.confirmation_id,
            high_value_confirmed=payload.high_value_confirmed,
            idempotency_key=payload.idempotency_key,
        )
        # Only schedule simulator when the order is newly PLACED
        if order.status == "PLACED" and len(order.status_history) == 1:
            background_tasks.add_task(simulate_order_lifecycle, order.id)
        return order
    except CommerceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/{order_id}", response_model=OrderResponse)
def get_order(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderResponse:
    try:
        return track_order(db, user_id=current_user.id, order_id=order_id)
    except CommerceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/{order_id}/cancel", response_model=OrderResponse)
def cancel_my_order(
    order_id: str,
    payload: CancelOrderRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderResponse:
    try:
        return cancel_order(
            db,
            user_id=current_user.id,
            order_id=order_id,
            reason=payload.reason if payload else None,
        )
    except CommerceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/{order_id}/events")
def stream_order_events(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """One-way SSE snapshot stream of the authenticated user's order state from Neon DB."""
    try:
        snapshot = track_order(db, user_id=current_user.id, order_id=order_id)
    except CommerceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    def _event_gen() -> Iterator[str]:
        payload = json.dumps(snapshot.model_dump(mode="json"))
        yield f"event: order_status\ndata: {payload}\n\n"

    return StreamingResponse(_event_gen(), media_type="text/event-stream")

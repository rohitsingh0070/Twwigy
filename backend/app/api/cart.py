"""Authenticated cart REST endpoints delegating to shared cart_service."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import User
from app.schemas.commerce import AddCartItemRequest, CartResponse, UpdateCartItemRequest
from app.security import get_current_user
from app.services import (
    CommerceError,
    add_to_cart,
    remove_cart_item,
    update_cart_item,
    view_cart,
)

router = APIRouter(prefix="/api/cart", tags=["cart"])


@router.get("", response_model=CartResponse)
def get_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    return view_cart(db, user_id=current_user.id)


@router.post("/items", response_model=CartResponse)
def add_item(
    payload: AddCartItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    try:
        return add_to_cart(
            db,
            user_id=current_user.id,
            dish_id=payload.dish_id,
            quantity=payload.quantity,
        )
    except CommerceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.patch("/items/{item_id}", response_model=CartResponse)
def patch_item(
    item_id: str,
    payload: UpdateCartItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    try:
        return update_cart_item(
            db,
            user_id=current_user.id,
            item_id=item_id,
            quantity=payload.quantity,
        )
    except CommerceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.delete("/items/{item_id}", response_model=CartResponse)
def delete_item(
    item_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    try:
        return remove_cart_item(
            db,
            user_id=current_user.id,
            item_id=item_id,
        )
    except CommerceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

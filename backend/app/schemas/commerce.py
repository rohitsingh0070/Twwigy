"""Pydantic schemas for cart, preview, confirmation, and order lifecycle."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class AddCartItemRequest(BaseModel):
    dish_id: str = Field(min_length=1, max_length=16)
    quantity: int = Field(default=1, ge=1, le=50)


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(ge=1, le=50)


class CartItemResponse(BaseModel):
    id: str
    dish_id: str
    restaurant_id: str
    restaurant_name: str
    dish_name: str
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    quantity: int
    unit_price: float
    line_total: float


class CartResponse(BaseModel):
    id: str | None = None
    status: str = "active"
    version: int = 0
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    items: list[CartItemResponse] = Field(default_factory=list)
    subtotal: float = 0.0
    delivery_fee: float = 0.0
    taxes: float = 0.0
    total: float = 0.0
    estimated_eta_minutes: int | None = None
    requires_high_value_approval: bool = False


class OrderPreviewRequest(BaseModel):
    cart_id: str | None = None


class OrderPreviewResponse(BaseModel):
    confirmation_id: str
    expires_at: datetime
    cart_id: str
    cart_version: int
    restaurant_id: str
    restaurant_name: str
    items: list[CartItemResponse]
    subtotal: float
    delivery_fee: float
    taxes: float
    total: float
    estimated_eta_minutes: int
    requires_high_value_approval: bool
    approval_message: str


class PlaceOrderRequest(BaseModel):
    confirmation_id: str = Field(min_length=1)
    high_value_confirmed: bool = False
    idempotency_key: str | None = Field(default=None, max_length=128)


class CancelOrderRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class OrderItemResponse(BaseModel):
    id: str
    dish_id: str
    dish_name_snapshot: str
    quantity: int
    unit_price_snapshot: float
    line_total: float


class OrderStatusHistoryResponse(BaseModel):
    status: str
    changed_at: datetime


class OrderResponse(BaseModel):
    id: str
    status: str
    subtotal: float
    delivery_fee: float
    taxes: float
    total: float
    address_snapshot: str
    cancel_reason: str | None = None
    created_at: datetime
    items: list[OrderItemResponse]
    status_history: list[OrderStatusHistoryResponse]

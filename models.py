"""Pydantic request and response models for INVENTRA 360."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3)
    password: str = Field(..., min_length=1)


class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    email: str = Field(..., min_length=5, max_length=120)
    password: str = Field(..., min_length=6, max_length=128)
    role: Literal["OWNER", "MANAGER", "STAFF"] = "STAFF"
    business_name: str = Field(default="Harbor Goods India Pvt. Ltd.", max_length=120)


class SKUCreate(BaseModel):
    sku_code: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=120)
    category: str = Field(..., min_length=2, max_length=60)
    supplier_id: int = Field(..., ge=1)
    unit_cost: float = Field(..., gt=0)
    selling_price: float = Field(..., gt=0)
    on_hand: int = Field(default=0, ge=0)
    allocated: int = Field(default=0, ge=0)
    lead_time_days: int = Field(default=7, ge=1, le=120)
    safety_stock_days: int = Field(default=5, ge=0, le=60)
    max_stock_days: int = Field(default=45, ge=5, le=365)


class SKUUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    category: str | None = Field(default=None, min_length=2, max_length=60)
    supplier_id: int | None = Field(default=None, ge=1)
    unit_cost: float | None = Field(default=None, gt=0)
    selling_price: float | None = Field(default=None, gt=0)
    on_hand: int | None = Field(default=None, ge=0)
    allocated: int | None = Field(default=None, ge=0)
    lead_time_days: int | None = Field(default=None, ge=1, le=120)
    safety_stock_days: int | None = Field(default=None, ge=0, le=60)
    max_stock_days: int | None = Field(default=None, ge=5, le=365)


class MovementCreate(BaseModel):
    sku_id: int = Field(..., ge=1)
    movement_type: Literal["sale", "restock", "adjustment"]
    quantity: int = Field(...)
    note: str = Field(default="", max_length=240)

    @field_validator("quantity")
    @classmethod
    def quantity_nonzero(cls, v: int) -> int:
        if v == 0:
            raise ValueError("Quantity must be non-zero.")
        return v


class POItemIn(BaseModel):
    sku_id: int = Field(..., ge=1)
    quantity: int = Field(..., ge=1)


class POCreate(BaseModel):
    supplier_id: int = Field(..., ge=1)
    items: list[POItemIn] = Field(..., min_length=1)
    ordering_cost_inr: float = Field(default=1500.0, ge=0)
    notes: str = Field(default="", max_length=240)


class WhatIfRequest(BaseModel):
    discount_pct: float = Field(default=15.0, ge=0, le=80)
    demand_lift_pct: float = Field(default=25.0, ge=-80, le=300)
    horizon_days: int = Field(default=30, ge=1, le=180)
    sku_id: int | None = Field(default=None, ge=1)


class AdvanceDayRequest(BaseModel):
    days: int = Field(default=1, ge=1, le=30)

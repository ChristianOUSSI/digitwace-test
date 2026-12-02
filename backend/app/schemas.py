import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from .models import PaymentStatus


class UserCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    balance: Decimal = Field(default=Decimal("0"), ge=0, max_digits=16, decimal_places=2)


class UserOut(BaseModel):
    id: uuid.UUID
    name: str
    balance: Decimal
    created_at: datetime

    model_config = {"from_attributes": True}


class PaymentCreate(BaseModel):
    user_id: uuid.UUID
    amount: Decimal = Field(gt=0, max_digits=16, decimal_places=2)
    reference: str | None = Field(default=None, min_length=1, max_length=64)


class PaymentOut(BaseModel):
    id: uuid.UUID
    reference: str
    user_id: uuid.UUID
    amount: Decimal
    status: PaymentStatus
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}

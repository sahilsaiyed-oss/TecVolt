from decimal import Decimal
from typing import List

from pydantic import BaseModel, EmailStr, Field


class CartItem(BaseModel):
    product_id: int = Field(gt=0)
    quantity: int = Field(gt=0)


class CustomerInput(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    phone: str = Field(min_length=7, max_length=30)
    address: str = Field(min_length=5, max_length=500)
    city: str = Field(min_length=2, max_length=100)
    state: str = Field(min_length=2, max_length=100)
    postal_code: str = Field(min_length=3, max_length=20)


class CheckoutInput(BaseModel):
    items: List[CartItem]
    customer: CustomerInput


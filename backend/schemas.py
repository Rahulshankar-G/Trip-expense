from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    field_validator,
    model_validator,
)


class MemberCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Friend name cannot be empty.")
        return value


class MemberRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    trip_id: int
    name: str


class TripCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Trip name cannot be empty.")
        return value


class TripRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    created_at: datetime


class TripDetail(TripRead):
    members: list[MemberRead]


class ExpenseItemCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    price: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    gst_percent: Decimal = Field(ge=0, le=100, max_digits=5, decimal_places=2)
    member_ids: list[StrictInt] = Field(min_length=1)

    @field_validator("name")
    @classmethod
    def item_name_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Item name cannot be empty.")
        return value

    @field_validator("member_ids")
    @classmethod
    def item_members_must_be_unique(cls, value: list[int]) -> list[int]:
        if len(set(value)) != len(value):
            raise ValueError("A person can only be assigned to an item once.")
        return value


class ExpenseCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    paid_by: int = Field(strict=True, gt=0)
    split_mode: Literal["equal", "subset", "itemized"]
    total: Decimal | None = Field(
        default=None, gt=0, max_digits=12, decimal_places=2
    )
    participants: list[StrictInt] | None = None
    items: list[ExpenseItemCreate] | None = None

    @field_validator("title")
    @classmethod
    def title_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Expense name cannot be empty.")
        return value

    @field_validator("participants")
    @classmethod
    def participants_must_be_unique(
        cls, value: list[StrictInt] | None
    ) -> list[StrictInt] | None:
        if value is not None and len(set(value)) != len(value):
            raise ValueError("A person can only be included once in a split.")
        return value

    @model_validator(mode="after")
    def validate_mode_fields(self):
        if self.split_mode == "equal":
            if self.total is None or self.items is not None:
                raise ValueError("Equal split requires total and no items.")
            if self.participants is not None:
                raise ValueError("Equal split automatically includes every friend.")
        elif self.split_mode == "subset":
            if self.total is None or self.items is not None:
                raise ValueError("Subset split requires total and no items.")
            if not self.participants:
                raise ValueError("Select at least one friend for a subset split.")
        elif self.total is not None or self.participants is not None:
            raise ValueError("Itemized split uses item prices and assignments.")
        elif not self.items:
            raise ValueError("Add at least one item to an itemized split.")
        return self


class ExpenseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    trip_id: int
    title: str
    paid_by: int
    total: Decimal
    created_at: datetime


class SettlementCreate(BaseModel):
    from_member: int = Field(strict=True, gt=0)
    to_member: int = Field(strict=True, gt=0)
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)


class SettlementRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    trip_id: int
    from_member: int
    to_member: int
    amount: Decimal
    created_at: datetime


class ActivityRead(BaseModel):
    id: int
    date: datetime
    description: str
    type: Literal["Expense", "Repayment"]
    paid_by: str
    amount: Decimal
    expense_id: int | None = None


class PayerTotal(BaseModel):
    member_id: int
    name: str
    total_paid: Decimal


class BuyerTotal(BaseModel):
    member_id: int
    name: str
    total_share: Decimal


class NetTotal(BaseModel):
    member_id: int
    name: str
    paid: Decimal
    share: Decimal
    net: Decimal
    status: Literal["gets_back", "owes", "settled"]


class SuggestedTransfer(BaseModel):
    from_member: int
    from_name: str
    to_member: int
    to_name: str
    amount: Decimal


class TripSummary(BaseModel):
    trip_id: int
    total_spend: Decimal
    activity: list[ActivityRead]
    payers: list[PayerTotal]
    buyers: list[BuyerTotal]
    nets: list[NetTotal]
    suggested_transfers: list[SuggestedTransfer]

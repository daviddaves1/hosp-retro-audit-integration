from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from hospaudit.domain.enums import AccountStatus, RulePrecedence, XmlConferenceResult
from hospaudit.ingestion.schemas import CardNumber, Code, Identifier


class StrictIn(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ContractIn(StrictIn):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]
    precedence: RulePrecedence = RulePrecedence.OPERATOR_FIRST
    payment_deadline_days: int = Field(default=30, ge=1, le=365)


class CardIn(StrictIn):
    card_number: CardNumber
    contract_code: Annotated[str, StringConstraints(pattern=r"^[0-9A-Za-z._-]{1,64}$")]


class CardsIn(StrictIn):
    cards: list[CardIn] = Field(min_length=1, max_length=5000)


class AuthorizedItem(StrictIn):
    code: Code
    quantity: Decimal = Field(default=Decimal("1"), gt=0, max_digits=12, decimal_places=4)


class AuthorizationIn(StrictIn):
    hospital_code: Annotated[str, StringConstraints(pattern=r"^[0-9A-Za-z._-]{1,64}$")]
    guide_number: Identifier
    card_number: CardNumber
    contract_code: Annotated[str, StringConstraints(pattern=r"^[0-9A-Za-z._-]{1,64}$")] | None = None
    valid_until: date
    authorized_items: list[AuthorizedItem] = Field(min_length=1, max_length=500)


class PaymentIn(StrictIn):
    paid_at: AwareDatetime


class XmlConferenceOut(BaseModel):
    account_id: uuid.UUID
    result: XmlConferenceResult
    status: AccountStatus
    divergences: list[dict[str, Any]]
    conferred_at: datetime

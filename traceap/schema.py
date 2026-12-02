from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Money = Annotated[Decimal, Field(ge=0, max_digits=16, decimal_places=2)]
Method = Literal["native", "ocr"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Page(Strict):
    number: int
    method: Method
    text: str


class Source(Strict):
    page: int
    method: Method
    snippet: str
    raw: str


class Value(Strict):
    status: Literal["found", "missing", "ambiguous"]
    normalized: str | None = None
    sources: list[Source] = Field(default_factory=list)


class Invoice(Strict):
    invoice_number: Value
    vendor_id: Value
    vendor_name: Value
    po_number: Value
    currency: Value
    gross_total: Value


class PurchaseOrder(Strict):
    po_number: str
    vendor_id: str
    vendor_name: str
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
    gross_total: Money


class Lookup(Strict):
    outcome: Literal[
        "found", "not_found", "unavailable", "invalid_response", "no_reference"
    ]
    po: PurchaseOrder | None = None

    @model_validator(mode="after")
    def consistent(self):
        if (self.outcome == "found") != (self.po is not None):
            raise ValueError("Inconsistent lookup response")
        return self


class Review(Strict):
    reviewer: str = Field(min_length=2, max_length=80)
    action: Literal["approve", "reject"]
    reason: str = Field(min_length=3, max_length=500)

from typing import Literal, Optional

from pydantic import BaseModel

Category = Literal[
    "meal", "transport", "accommodation", "equipment", "software", "services", "other"
]


class LineItem(BaseModel):
    description: str
    amount: float
    category: Category
    is_alcohol: bool
    is_personal: bool


class Document(BaseModel):
    vendor: str
    document_number: str
    date: str
    time: Optional[str] = None
    currency: str
    total: float
    items: list[LineItem]
    nights: Optional[int] = None
    transport_type: Optional[Literal["public", "taxi", "other"]] = None
    client_name: Optional[str] = None
    has_clear_purpose: bool
    matches_claim: bool
    note: str

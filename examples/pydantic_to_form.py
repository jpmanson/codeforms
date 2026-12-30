"""
Ejemplo de importación: de un modelo de Pydantic a un formulario, y de vuelta al modelo.
"""

from datetime import date
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, EmailStr, Field

from codeforms import from_json_schema, validate_submission


class Priority(str, Enum):
    low = "low"
    high = "high"


class Item(BaseModel):
    product: str = Field(min_length=1, title="Product")
    quantity: int = Field(gt=0, title="Quantity")


class Order(BaseModel):
    email: EmailStr = Field(title="Email")
    priority: Priority = Field(Priority.low, title="Priority")
    delivery: Optional[date] = Field(None, title="Delivery date")
    items: List[Item] = Field(min_length=1, title="Items")


if __name__ == "__main__":
    result = from_json_schema(Order.model_json_schema())
    for issue in [*result.errors, *result.warnings]:
        print(issue.severity, issue.path, issue.message)
    form = result.form

    print("=== Fields ===")
    for field in form.fields:
        print(f"{field.name}: {type(field).__name__}, required={field.required}")

    print("\n=== Submission ===")
    sent = {
        "email": "ada@example.com",
        "priority": "high",
        "delivery": "",
        "items": '[{"product": "Book", "quantity": "2"}]',
    }
    validated = validate_submission(form, sent)
    print(repr(Order.model_validate(validated["data"])))

    sent["items"] = '[{"product": "Book", "quantity": "0"}]'
    print(validate_submission(form, sent)["errors"])

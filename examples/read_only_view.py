"""
Ejemplo de vista de solo lectura: el comprobante de un pedido ya cargado.
"""

from codeforms import (
    CheckboxField,
    DateField,
    FieldGroup,
    FileField,
    Form,
    NumberField,
    ObjectListField,
    SelectField,
    SelectOption,
    TextareaField,
    TextField,
)

form = Form(
    name="order",
    strict=True,
    content=[
        FieldGroup(
            title="Customer",
            fields=[
                TextField(name="name", label="Name", required=True),
                SelectField(
                    name="country",
                    label="Country",
                    options=[
                        SelectOption(value="ar", label="Argentina"),
                        SelectOption(value="uy", label="Uruguay"),
                    ],
                ),
                DateField(name="delivery", label="Delivery date"),
            ],
        ),
        FieldGroup(
            title="Order",
            fields=[
                ObjectListField(
                    name="items",
                    label="Items",
                    fields=[
                        TextField(name="product", label="Product"),
                        NumberField(name="quantity", label="Quantity"),
                        NumberField(name="price", label="Price"),
                    ],
                ),
                CheckboxField(name="gift", label="Gift wrap"),
                TextareaField(name="notes", label="Notes"),
                FileField(name="receipt", label="Receipt"),
            ],
        ),
    ],
)

data = {
    "name": "Ada Lovelace",
    "country": "uy",
    "delivery": "2026-02-01",
    "items": [
        {"product": "Book", "quantity": 2, "price": 1500},
        {"product": "Pen", "quantity": 10, "price": 99.5},
    ],
    "gift": True,
    "receipt": "receipt-001.pdf",
}

if __name__ == "__main__":
    print(
        form.view(
            data,
            output_format="html_bootstrap5",
            formatters={"items.price": lambda value: f"$ {value:,.2f}"},
        )
    )

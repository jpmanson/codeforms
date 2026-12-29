"""
Ejemplo de integración con FastAPI.

    pip install "codeforms[fastapi]" uvicorn
    python examples/fastapi_app.py

- GET /        muestra el formulario
- POST /       lo valida y, si hay errores, lo vuelve a mostrar con lo que se cargó
- POST /api    recibe los mismos datos como JSON o formulario y responde 422 si hay errores
"""

from html import escape

from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse

from codeforms import (
    EmailField,
    Form,
    NumberField,
    SelectField,
    SelectOption,
    TextField,
    VisibilityRule,
    validate_submission,
)
from codeforms.fastapi import FormDependency, read_submission

form = Form(
    name="signup",
    action="/",
    attributes={"method": "post"},
    strict=True,
    content=[
        TextField(name="name", label="Name", required=True),
        EmailField(name="email", label="Email", required=True),
        NumberField(name="age", label="Age", min_value=18),
        SelectField(
            name="source",
            label="How did you find us?",
            options=[
                SelectOption(value="search", label="Search"),
                SelectOption(value="other", label="Other"),
            ],
        ),
        TextField(
            name="detail",
            label="Tell us more",
            required=True,
            visible_when=[VisibilityRule(field="source", value="other")],
        ),
    ],
)
signup = FormDependency(form)
app = FastAPI()


def page(shown: Form, errors: list) -> str:
    exported = shown.export("html", id="signup", submit=True)
    items = "".join(f"<li>{escape(error['message'])}</li>" for error in errors)
    return (
        f"<!DOCTYPE html><ul>{items}</ul>{exported['output']}"
        f"{exported['javascript_validation_code']}"
    )


@app.get("/", response_class=HTMLResponse)
async def show():
    return page(form, [])


@app.post("/", response_class=HTMLResponse)
async def receive(request: Request):
    data = await read_submission(request, form)
    result = validate_submission(form, data)
    if result["success"]:
        return f"<p>Thanks, {escape(result['data']['name'])}</p>"
    # Una copia: el formulario es el mismo para todos los pedidos
    filled = form.model_copy(deep=True).set_default_values(data)
    return HTMLResponse(page(filled, result["errors"]), status_code=422)


@app.post("/api", openapi_extra=signup.openapi_extra)
async def receive_api(data: dict = Depends(signup)):
    return data


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app)

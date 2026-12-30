"""Integración con FastAPI. Se instala con ``pip install "codeforms[fastapi]"``.

    signup = FormDependency(form)

    @app.post("/signup", openapi_extra=signup.openapi_extra)
    async def create(data: dict = Depends(signup)): ...
"""

from typing import Any, Dict, List, Optional

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from starlette.datastructures import FormData, UploadFile

from codeforms.export import form_to_json_schema
from codeforms.fields import FormFieldBase
from codeforms.forms import Form
from codeforms.submission import _location, is_multiple, validate_submission

_FORM_TYPES = ("application/x-www-form-urlencoded", "multipart/form-data")


class FormDependency:
    """Dependencia que lee, valida y devuelve los datos enviados con un formulario.

    Acepta JSON y formularios HTML. Si hay errores responde 422 con el formato de FastAPI.
    ``step`` y ``respect_visibility`` son los de ``validate_submission``.
    """

    def __init__(
        self,
        form: Form,
        step: Optional[int] = None,
        respect_visibility: Optional[bool] = None,
    ):
        self.form = form
        self.step = step
        self.respect_visibility = respect_visibility

    async def __call__(self, request: Request) -> Dict[str, Any]:
        data = await read_submission(request, self.form)
        result = validate_submission(
            self.form, data, step=self.step, respect_visibility=self.respect_visibility
        )
        if not result["success"]:
            raise RequestValidationError(
                [
                    _error("form_error", error["message"], *_location(error["field"]))
                    for error in result["errors"]
                ]
            )
        return result["data"]

    @property
    def openapi_extra(self) -> Dict[str, Any]:
        """Documenta el cuerpo del pedido: FastAPI no lo puede deducir de la dependencia."""
        fields = self.form.fields
        if self.step is not None:
            fields = self.form.get_steps()[self.step].fields
        schema = form_to_json_schema(
            Form(name=self.form.name, content=fields, strict=self.form.strict)
        )
        del schema["$schema"]  # OpenAPI 3.1 ya usa JSON Schema
        for field in fields:
            if field.field_type_value == "file":  # no se envía en base64: el largo es otro
                sent = schema["properties"][field.name]
                sent.get("items", sent).pop("maxLength", None)
        has_files = any(field.field_type_value == "file" for field in fields)
        media_types = ["multipart/form-data"]
        if not has_files:
            media_types = ["application/json", "application/x-www-form-urlencoded"]
        return {
            "requestBody": {
                "required": True,
                "content": {name: {"schema": schema} for name in media_types},
            }
        }


async def read_submission(request: Request, form: Form) -> Dict[str, Any]:
    """Los datos enviados, sin validar, como los espera ``validate_submission``.

    Sirve cuando el formulario se elige en cada pedido, o para volver a mostrarlo con sus
    errores en vez de responder 422.
    """
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type in _FORM_TYPES:
        return _from_html(form, await request.form())
    if content_type != "application/json" and not content_type.endswith("+json"):
        raise HTTPException(415, "Expected JSON or form data")
    try:
        data = await request.json()
    except (ValueError, RecursionError):
        raise RequestValidationError([_error("json_invalid", "JSON decode error")])
    if not isinstance(data, dict):
        raise RequestValidationError([_error("dict_type", "Input should be an object")])
    return data


def _error(kind: str, message: str, *path: Any) -> Dict[str, Any]:
    # Sin el valor recibido: podría ser una contraseña o un archivo
    return {"type": kind, "loc": ("body", *path), "msg": message}


def _from_html(form: Form, sent: FormData) -> Dict[str, Any]:
    data: Dict[str, Any] = {}
    for field in form.fields:
        # Un campo de archivo sin elegir se envía como un archivo sin nombre
        values = [
            value
            for value in sent.getlist(field.name)
            if not (isinstance(value, UploadFile) and not value.filename)
        ]
        if not values:
            continue
        if _takes_many(field, values):
            data[field.name] = values
        elif form.strict or not _is_blank(field, values[-1]):
            data[field.name] = values[-1]
    return data


def _takes_many(field: FormFieldBase, values: List[Any]) -> bool:
    kind = field.field_type_value
    if kind == "list":
        return len(values) > 1  # un solo valor puede ser la lista en JSON
    return is_multiple(field) or (kind == "file" and field.multiple)


def _is_blank(field: FormFieldBase, value: Any) -> bool:
    """Un campo común sin completar, que no se puede leer como email, número, etc. Con
    ``default_value`` no se omite: se guardaría ese valor aunque se haya borrado."""
    if value != "" or field.default_value is not None:
        return False
    if hasattr(field, "options"):
        return all(option.value != "" for option in field.options)
    return field.field_type_value in ("email", "number", "date")

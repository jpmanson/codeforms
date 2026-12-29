"""Validación de los datos enviados con un formulario.

``validate_submission`` es el punto de entrada para un servidor. Un formulario común se
valida como siempre (``validate_form_data``). Uno con ``strict=True`` se valida con todo lo
que declara: visibilidad, patrones, largos, fechas, cantidades y listas de objetos.
"""

import json
import math
import re
from datetime import date, datetime, time
from typing import Any, Dict, List, Optional, Set, Tuple

from codeforms.fields import FormFieldBase
from codeforms.forms import Form, evaluate_visibility, validate_form_data
from codeforms.i18n import t

_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_INTEGER = re.compile(r"[+-]?[0-9]{1,400}")
_TRUE_VALUES = {"on", "true", "1"}


class _Invalid(ValueError):
    """El valor no es del tipo del campo."""


def validate_submission(form: Form, data: Dict[str, Any]) -> Dict[str, Any]:
    """Valida los datos enviados. Devuelve ``success``, ``data``, ``errors`` y ``message``.

    En un formulario estricto, ``data`` trae los valores con su tipo (número, booleano,
    lista) y no incluye los campos vacíos, ocultos ni de solo lectura: un campo de solo
    lectura muestra un dato, y lo que llegue para él no es confiable.
    """
    return validate_form_data(form, data)  # si es estricto, usa validate_strict


def validate_strict(
    form: Form,
    data: Dict[str, Any],
    only: Optional[List[FormFieldBase]] = None,
    respect_visibility: bool = True,
) -> Dict[str, Any]:
    """Valida un formulario estricto. ``only`` limita el resultado a esos campos, por ejemplo
    los de un paso: las condiciones igual pueden depender de los demás."""
    names = None if only is None else {field.name for field in only}
    values, errors = _validate_fields(
        form.fields, data, only=names, respect_visibility=respect_visibility
    )
    return {
        "success": not errors,
        "data": None if errors else values,
        "errors": errors,
        "message": t("form.data_validation_error")
        if errors
        else t("form.validation_success"),
    }


def is_empty(value: Any) -> bool:
    return value is None or value == [] or (isinstance(value, str) and not value.strip())


def is_multiple(field: FormFieldBase) -> bool:
    """El valor del campo es una lista de opciones."""
    if field.field_type_value == "checkbox":
        return hasattr(field, "options")
    return field.field_type_value == "select" and field.multiple


def _validate_fields(
    fields: List[FormFieldBase],
    data: Dict[str, Any],
    prefix: str = "",
    only: Optional[Set[str]] = None,
    respect_visibility: bool = True,
) -> Tuple[Dict[str, Any], List[dict]]:
    values: Dict[str, Any] = {}
    invalid: Dict[str, str] = {}
    for field in fields:
        try:
            values[field.name] = _parse(field, data.get(field.name))
        except _Invalid as error:
            invalid[field.name] = str(error)
            values[field.name] = None

    result, errors = {}, []
    for field in _visible_fields(fields, values) if respect_visibility else fields:
        if only is not None and field.name not in only:
            continue
        if field.readonly or field.field_type_value == "content":
            continue
        path = prefix + field.name
        value = values[field.name]
        if field.name in invalid:
            errors.append({"field": path, "message": invalid[field.name]})
        elif is_empty(value) or (value is False and field.required):
            if field.required:
                name = field.label or field.name
                errors.append(
                    {"field": path, "message": t("field.required_named", name=name)}
                )
        elif field.field_type_value == "object-list":
            rows = []
            for index, row in enumerate(value):
                row_values, row_errors = _validate_fields(
                    field.fields,
                    row,
                    f"{path}[{index}].",
                    respect_visibility=respect_visibility,
                )
                rows.append(row_values)
                errors.extend(row_errors)
            errors.extend(
                {"field": path, "message": m} for m in _check_count(field, value)
            )
            result[field.name] = rows
        else:
            errors.extend({"field": path, "message": m} for m in _check(field, value))
            result[field.name] = value
    return result, errors


def _visible_fields(
    fields: List[FormFieldBase], values: Dict[str, Any]
) -> List[FormFieldBase]:
    """Un campo oculto cuenta como vacío para los que dependen de él."""
    visible = list(fields)
    for _ in range(len(fields) + 1):  # el tope corta las dependencias circulares
        names = {field.name for field in visible}
        shown = {name: value for name, value in values.items() if name in names}
        current = [field for field in fields if evaluate_visibility(field, shown)]
        if current == visible:
            break
        visible = current
    return visible


def _parse(field: FormFieldBase, raw: Any) -> Any:
    """Pasa lo que envía un formulario HTML al tipo del campo."""
    kind = field.field_type_value

    if kind == "checkbox" and not is_multiple(field):
        if isinstance(raw, str):
            return raw.lower() in _TRUE_VALUES or raw == field.value
        return bool(raw)

    if kind in ("object-list", "list"):
        if isinstance(raw, str) and raw.strip().startswith("["):
            try:
                raw = json.loads(raw)
            except ValueError:
                raise _Invalid(t("select.value_must_be_list"))
        if is_empty(raw):
            return None
        if kind == "list" and isinstance(raw, str):
            raw = [raw]
        if not isinstance(raw, list) or (
            kind == "object-list" and not all(isinstance(row, dict) for row in raw)
        ):
            raise _Invalid(t("select.value_must_be_list"))
        return raw

    if is_multiple(field):
        values = raw if isinstance(raw, list) else [raw]
        return [str(value) for value in values if not is_empty(value)]

    if is_empty(raw):
        return None

    if kind == "number":
        try:
            number = float(raw)
        except (TypeError, ValueError, OverflowError):
            raise _Invalid(t("number.invalid"))
        if isinstance(raw, bool) or not math.isfinite(number):
            raise _Invalid(t("number.invalid"))
        if isinstance(raw, int):
            return raw
        if isinstance(raw, str) and _INTEGER.fullmatch(raw.strip()):
            return int(raw)  # float pierde dígitos a partir de 2**53
        return int(number) if number.is_integer() else number

    if isinstance(raw, (list, dict)) and kind != "file":
        raise _Invalid(t("field.invalid_value"))
    return raw if kind in ("file", "hidden") else str(raw)


def _check_count(field: FormFieldBase, value: list) -> List[str]:
    errors = []
    if field.min_items is not None and len(value) < field.min_items:
        errors.append(t("list.min_items", min=field.min_items))
    if field.max_items is not None and len(value) > field.max_items:
        errors.append(t("list.max_items", max=field.max_items))
    return errors


def _check(field: FormFieldBase, value: Any) -> List[str]:
    kind = field.field_type_value
    errors = []

    if hasattr(field, "options"):
        valid = {option.value for option in field.options}
        unknown = set(value if isinstance(value, list) else [value]) - valid
        if unknown:
            errors.append(t("select.invalid_options"))
        minimum = getattr(field, "min_selected", None)
        maximum = getattr(field, "max_selected", None)
        if minimum is not None and len(value) < minimum:
            errors.append(t("select.min_selected", min=minimum))
        if maximum is not None and len(value) > maximum:
            errors.append(t("select.max_selected", max=maximum))

    elif kind == "list":
        from codeforms.forms import _validate_primitive_list_item

        errors += _check_count(field, value)
        checked = (_validate_primitive_list_item(field.item_type, v) for v in value)
        errors += [message for _, message in checked if message]

    elif kind == "number":
        if field.min_value is not None and value < field.min_value:
            errors.append(t("number.min_value", min=format_number(field.min_value)))
        if field.max_value is not None and value > field.max_value:
            errors.append(t("number.max_value", max=format_number(field.max_value)))

    elif kind == "email" and not _EMAIL.fullmatch(value):
        errors.append(t("email.invalid"))

    elif kind == "url" and not value.startswith(("http://", "https://")):
        errors.append(t("url.invalid_scheme"))

    elif kind == "date":
        errors += _check_date(field, value)

    elif kind in ("datetime-local", "time"):
        parser = datetime if kind == "datetime-local" else time
        try:
            parser.fromisoformat(value)
        except ValueError:
            errors.append(t(f"{'datetime' if parser is datetime else 'time'}.invalid"))

    if isinstance(value, str):
        minimum = getattr(field, "minlength", None)
        maximum = getattr(field, "maxlength", None)
        if minimum is not None and len(value) < minimum:
            errors.append(t("text.minlength", min=minimum))
        if maximum is not None and len(value) > maximum:
            errors.append(t("text.maxlength", max=maximum))
        pattern = getattr(field, "pattern", None)
        if pattern and not re.match(pattern, value):
            errors.append(t("text.pattern_mismatch"))

    errors += [rule.message for rule in field.validation_rules if _fails(rule, value)]
    return errors


def _check_date(field: FormFieldBase, value: str) -> List[str]:
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return [t("date.invalid_format")]
    if field.min_date is not None and parsed < field.min_date:
        return [t("date.min_date", min=field.min_date)]
    if field.max_date is not None and parsed > field.max_date:
        return [t("date.max_date", max=field.max_date)]
    return []


def _fails(rule: Any, value: Any) -> bool:
    if rule.type == "regex":
        return re.search(str(rule.value), str(value)) is None
    if rule.type == "minlength":
        return len(value) < int(rule.value)
    if rule.type == "maxlength":
        return len(value) > int(rule.value)
    if rule.type in ("min", "max"):
        try:
            number, limit = float(value), float(rule.value)
        except (TypeError, ValueError):
            return False
        return number < limit if rule.type == "min" else number > limit
    return False


def format_number(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else str(value)

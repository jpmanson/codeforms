"""Validación de los datos enviados con un formulario.

``validate_submission`` es el punto de entrada para un servidor. Un formulario común se
valida como siempre: tipos, opciones y límites básicos. Uno con ``strict=True`` se valida con todo lo
que declara: visibilidad, patrones, largos, fechas, cantidades y listas de objetos.
"""

import json
import math
import re
from datetime import date, datetime, time
from fractions import Fraction
from typing import Any, Dict, List, Optional, Set, Tuple, Type, Union

from pydantic import BaseModel, ValidationError, create_model, model_validator
from pydantic_core import PydanticCustomError

from codeforms.fields import (
    FieldComparison,
    FormFieldBase,
    SelectOption,
    initial_choices,
    input_text,
)
from codeforms.files import check_files, is_blank_file
from codeforms.forms import (
    ORDERING,
    Form,
    _validate_all_fields,
    _validate_visible_fields,
    evaluate_visibility,
)
from codeforms.i18n import t

_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_INTEGER = re.compile(r"[+-]?[0-9]{1,400}")
_TRUE_VALUES = {"on", "true", "1"}


class _Invalid(ValueError):
    """El valor no es del tipo del campo."""


def validate_submission(
    form: Form,
    data: Dict[str, Any],
    step: Optional[int] = None,
    respect_visibility: Optional[bool] = None,
) -> Dict[str, Any]:
    """Valida los datos enviados. Devuelve siempre ``success``, ``data`` (None si hay
    errores), ``errors`` y ``message``.

    ``step`` valida solo ese paso de un wizard. ``respect_visibility`` omite los campos
    ocultos: es lo normal en un formulario estricto y al validar un paso; en los demás hay
    que pedirlo.

    En un formulario estricto, ``data`` trae los valores con su tipo (número, booleano,
    lista) y no incluye los campos vacíos, ocultos ni de solo lectura: un campo de solo
    lectura muestra un dato, y lo que llegue para él no es confiable.
    """
    if step is None and not form.strict and not respect_visibility:
        result = _validate_all_fields(form, data)
    else:
        result = _validate_visible_fields(
            form, data, respect_visibility is not False, step
        )
    return {"data": None, "errors": [], **result}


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
    return (
        value is None or value == [] or (isinstance(value, str) and not value.strip())
    )


def is_multiple(field: FormFieldBase) -> bool:
    """El valor del campo es una lista de opciones."""
    if field.field_type_value == "checkbox":
        return hasattr(field, "options")
    return field.field_type_value == "select" and field.multiple


def available_options(
    field: FormFieldBase, values: Dict[str, Any]
) -> List[SelectOption]:
    """Opciones que se pueden elegir según ``dependent_options``."""
    config = field.dependent_options
    if config is None:
        return field.options
    parent = values.get(config.depends_on)
    options: Dict[str, SelectOption] = {}
    for item in parent if isinstance(parent, list) else [parent]:
        key = str(item).lower() if isinstance(item, bool) else str(item)
        for option in config.options_map.get(key, []) if item is not None else []:
            options.setdefault(option.value, option)
    return list(options.values())


def _parent_values(
    fields: List[FormFieldBase], values: Dict[str, Any]
) -> Dict[str, Any]:
    """Un campo de solo lectura vale lo que muestra el formulario, no lo que se envió."""
    result = {}
    for field in fields:
        value = values[field.name]
        if field.readonly:
            value = field.default_value
            if hasattr(field, "options"):
                value = sorted(initial_choices(field))
        result[field.name] = value
    return result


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
    shown = _visible_fields(fields, values) if respect_visibility else fields
    parents = _parent_values(shown, values)
    by_name = {field.name: field for field in shown}
    for field in shown:
        if only is not None and field.name not in only:
            continue
        if field.readonly or field.field_type_value == "content":
            continue
        path = prefix + field.name
        value = values[field.name]
        options = (
            available_options(field, parents) if hasattr(field, "options") else None
        )
        if field.name in invalid:
            errors.append({"field": path, "message": invalid[field.name]})
        elif is_empty(value) or (value is False and field.required):
            # Sin opciones para lo elegido en el otro campo no hay nada que completar
            if field.required and (options or not field.dependent_options):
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
            errors.extend(
                {"field": path, "message": m} for m in _check(field, value, options)
            )
            errors.extend(
                {"field": path, "message": comparison_message(field, rule, other)}
                for rule in field.compare_with or []
                for other in [by_name.get(rule.field)]
                if other and not _compares(field, value, rule, other, parents)
            )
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

    if kind == "file":
        files = raw if isinstance(raw, list) else [raw]
        files = [item for item in files if not (is_empty(item) or is_blank_file(item))]
        if field.multiple:
            return files
        if len(files) > 1:
            raise _Invalid(t("file.invalid"))
        return files[0] if files else None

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

    if isinstance(raw, (list, dict)):
        raise _Invalid(t("field.invalid_value"))
    return raw if kind == "hidden" else str(raw)


def _check_count(field: FormFieldBase, value: list) -> List[str]:
    errors = []
    if field.min_items is not None and len(value) < field.min_items:
        errors.append(t("list.min_items", min=field.min_items))
    if field.max_items is not None and len(value) > field.max_items:
        errors.append(t("list.max_items", max=field.max_items))
    return errors


def _length(value: Any) -> int:
    """Un navegador envía cada salto de línea como dos caracteres, pero cuenta uno."""
    return len(value.replace("\r\n", "\n") if isinstance(value, str) else value)


def off_step(field: FormFieldBase, value: Any) -> bool:
    """Con fracciones: 0.3 es múltiplo de 0.1, aunque no lo sea en punto flotante."""
    if not field.step or field.step < 0:
        return False
    distance = Fraction(str(value)) - Fraction(str(field.min_value or 0))
    return distance % Fraction(str(field.step)) != 0


def _check(
    field: FormFieldBase, value: Any, options: Optional[List[SelectOption]] = None
) -> List[str]:
    kind = field.field_type_value
    errors = []

    if options is not None:
        valid = {option.value for option in options}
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
        if off_step(field, value):
            errors.append(step_message(field))

    elif kind == "email" and not _EMAIL.fullmatch(value):
        errors.append(t("email.invalid"))

    elif kind == "url" and not value.startswith(("http://", "https://")):
        errors.append(t("url.invalid_scheme"))

    elif kind == "date":
        errors += _check_date(field, value)

    elif kind == "file":
        errors += check_files(field, value, with_type=True)

    elif kind in ("datetime-local", "time"):
        parser = datetime if kind == "datetime-local" else time
        try:
            parser.fromisoformat(value)
        except ValueError:
            errors.append(t(f"{'datetime' if parser is datetime else 'time'}.invalid"))

    if isinstance(value, str):
        minimum = getattr(field, "minlength", None)
        maximum = getattr(field, "maxlength", None)
        if minimum is not None and _length(value) < minimum:
            errors.append(t("text.minlength", min=minimum))
        if maximum is not None and _length(value) > maximum:
            errors.append(t("text.maxlength", max=maximum))
        pattern = getattr(field, "pattern", None)
        if pattern and not re.match(pattern, value):
            errors.append(t("text.pattern_mismatch"))

    errors += [rule.message for rule in field.validation_rules if _fails(rule, value)]
    return errors


_PARSERS = {"date": date, "datetime-local": datetime, "time": time}


def _compares(
    field: FormFieldBase,
    value: Any,
    rule: FieldComparison,
    other: FormFieldBase,
    values: Dict[str, Any],
) -> bool:
    limit = values[other.name]
    try:
        if other.readonly and limit is not None:  # puede no tener el tipo del campo
            limit = _parse(other, input_text(limit))
        if is_empty(limit):
            return True
        parser = _PARSERS.get(field.field_type_value)
        if parser:
            value, limit = parser.fromisoformat(value), parser.fromisoformat(limit)
    except ValueError:  # el error es de ese campo, no de la comparación
        return True
    if rule.operator in ("equals", "not_equals"):
        return (value == limit) == (rule.operator == "equals")
    try:
        return ORDERING[rule.operator](value, limit)
    except TypeError:  # una hora con zona y otra sin zona
        return False


def comparison_message(
    field: FormFieldBase, rule: FieldComparison, other: FormFieldBase
) -> str:
    if rule.message:
        return rule.message
    is_date = field.field_type_value in _PARSERS and "equals" not in rule.operator
    key = f"compare.{'date.' if is_date else ''}{rule.operator}"
    return t(key, other=other.label or other.name)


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
        return _length(value) < int(rule.value)
    if rule.type == "maxlength":
        return _length(value) > int(rule.value)
    if rule.type in ("min", "max", "gt", "lt"):
        try:
            number, limit = float(value), float(rule.value)
        except (TypeError, ValueError):
            return False
        return {
            "min": number < limit,
            "max": number > limit,
            "gt": number <= limit,
            "lt": number >= limit,
        }[rule.type]
    return False


def format_number(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else str(value)


def step_message(field: FormFieldBase) -> str:
    return t(
        "number.step",
        step=format_number(field.step),
        min=format_number(field.min_value or 0),
    )


def strict_model(form: Form) -> Type[BaseModel]:
    """Modelo Pydantic que valida con ``validate_strict``. Los campos que pueden faltar
    (opcionales, condicionales o de solo lectura) valen None."""

    def check_form(cls: Any, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        result = validate_strict(form, data)
        if not result["errors"]:
            return result["data"]
        raise ValidationError.from_exception_data(
            cls.__name__,
            [
                {
                    # El mensaje va como dato: puede tener llaves
                    "type": PydanticCustomError(
                        "form_error", "{message}", {"message": error["message"]}
                    ),
                    "loc": _location(error["field"]),
                    "input": data.get(_location(error["field"])[0]),
                }
                for error in result["errors"]
            ],
        )

    definitions: Dict[str, Any] = {}
    for field in form.fields:
        if field.field_type_value == "content":
            continue
        always = field.required and not (
            field.visible_when or field.readonly or field.dependent_options
        )
        kind = _python_type(field)
        definitions[field.name] = (kind, ...) if always else (Optional[kind], None)
    return create_model(
        f"Dynamic{form.name.title()}Data",
        __validators__={
            "check_form": model_validator(mode="before")(classmethod(check_form))
        },
        **definitions,
    )


def _python_type(field: FormFieldBase) -> Any:
    kind = field.field_type_value
    if kind == "object-list":
        return List[Dict[str, Any]]
    if kind == "list":
        return List[Any]
    if is_multiple(field):
        return List[str]
    types = {"checkbox": bool, "number": Union[int, float], "date": date}
    return types.get(kind, Any if kind in ("file", "hidden") else str)


def _location(path: str) -> Tuple[Union[str, int], ...]:
    """``items[0].nombre`` como ("items", 0, "nombre")."""
    match = re.fullmatch(r"(.+?)\[(\d+)\]\.(.+)", path)
    if not match:
        return (path,)
    return (match.group(1), int(match.group(2)), *_location(match.group(3)))

"""Cuándo es obligatorio un campo, como condiciones ``if``/``then`` de JSON Schema."""

from typing import Any, Dict, List, Optional

from codeforms.fields import FormFieldBase, VisibilityRule
from codeforms.forms import _rule_holds

_LIMITS = {
    "gt": "exclusiveMinimum",
    "gte": "minimum",
    "lt": "exclusiveMaximum",
    "lte": "maximum",
}
_EMPTY = {"enum": [None, "", []]}


def requirements(fields: List[FormFieldBase], strict: bool) -> Dict[str, Any]:
    """``required`` y ``allOf`` para un objeto con esos campos.

    Un campo con ``visible_when`` solo es obligatorio cuando está visible. Si la condición no
    se puede expresar (por ejemplo, comparar fechas), queda como opcional y la controla el
    servidor: es preferible a rechazar datos válidos.
    """
    by_name = {field.name: field for field in fields}
    required: List[str] = []
    conditional: List[Dict[str, Any]] = []
    for field in fields:
        if not field.required or field.field_type_value == "content":
            continue
        if strict and field.readonly:
            continue  # lo que se envíe para él se ignora
        rules = list(field.visible_when or [])
        if strict and field.dependent_options and hasattr(field, "options"):
            rule = _has_options(field, by_name)
            if rule is None:
                continue
            rules.append(rule)
        if not rules:
            required.append(field.name)
            continue
        conditions = [_condition(rule, by_name, strict) for rule in rules]
        if None in conditions:
            continue
        test = conditions[0] if len(conditions) == 1 else {"allOf": conditions}
        for item in conditional:  # los campos con la misma condición van juntos
            if item["if"] == test:
                item["then"]["required"].append(field.name)
                break
        else:
            conditional.append({"if": test, "then": {"required": [field.name]}})

    result: Dict[str, Any] = {}
    if required:
        result["required"] = required
    if conditional:
        result["allOf"] = conditional
    return result


def _has_options(
    field: FormFieldBase, by_name: Dict[str, FormFieldBase]
) -> Optional[VisibilityRule]:
    """Un campo estricto sin opciones para lo elegido en el otro no es obligatorio."""
    config = field.dependent_options
    parent = by_name.get(config.depends_on)
    if parent is None or parent.readonly:
        return None
    keys = [key for key, options in config.options_map.items() if options]
    if not hasattr(parent, "options"):
        if parent.field_type_value != "checkbox":
            return None
        keys = [key == "true" for key in keys if key in ("true", "false")]
    elif parent.field_type_value == "checkbox" or getattr(parent, "multiple", False):
        if not keys:
            return None
        return VisibilityRule(
            any_of=[
                VisibilityRule(field=parent.name, operator="contains", value=key)
                for key in keys
            ]
        )
    return VisibilityRule(field=parent.name, operator="in", value=keys)


def _condition(
    rule: VisibilityRule, by_name: Dict[str, FormFieldBase], strict: bool
) -> Optional[Dict[str, Any]]:
    """Esquema que cumplen los datos cuando se cumple la regla; None si no se puede."""
    if rule.any_of:
        options = [_condition(item, by_name, strict) for item in rule.any_of]
        return None if None in options else {"anyOf": options}

    matcher = _matcher(rule)
    if matcher is None:
        return None
    source = by_name.get(rule.field)
    is_checkbox = (
        source is not None
        and source.field_type_value == "checkbox"
        and not hasattr(source, "options")
    )
    # Una casilla sin marcar no se envía: en un formulario estricto vale False
    absent = False if strict and is_checkbox else None
    condition: Dict[str, Any] = {"properties": {rule.field: matcher}}
    if not _rule_holds(rule, {rule.field: absent}):
        condition["required"] = [rule.field]
    return condition


def _matcher(rule: VisibilityRule) -> Optional[Dict[str, Any]]:
    """Esquema del valor cuando el campo de la regla está presente."""
    value, operator = rule.value, rule.operator
    if operator == "equals":
        return {"const": value}
    if operator == "not_equals":
        return {"not": {"const": value}}
    if operator in ("in", "not_in"):
        # ``enum`` no admite repetidos; la clave distingue 1 de True, que en Python son iguales
        unique = {(type(item), str(item)): item for item in value or []}
        found = {"enum": list(unique.values())} if unique else {"not": {}}
        return found if operator == "in" else {"not": found}
    if operator in _LIMITS:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        return {"type": "number", _LIMITS[operator]: value}
    if operator in ("contains", "not_contains"):
        found = {
            "anyOf": [
                {"const": value},
                {"type": "array", "contains": {"const": value}},
            ]
        }
        return found if operator == "contains" else {"not": found}
    if operator == "is_empty":
        return _EMPTY
    if operator == "is_not_empty":
        return {"not": _EMPTY}
    return {}  # un operador desconocido no oculta el campo

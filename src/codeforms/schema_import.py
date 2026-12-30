"""Importa un JSON Schema como formulario, por ejemplo el de un modelo de Pydantic.

    result = from_json_schema(Model.model_json_schema())
    if result.form is None:
        for issue in result.errors: ...

Lo que no tiene equivalente se informa: es un error si el dato no se puede cargar con un
formulario, y una advertencia si se puede cargar pero hay una regla que no se controla.
"""

import json
import re
from fractions import Fraction
from math import ceil
from typing import Any, Dict, List, NamedTuple, Optional, Set, Tuple, Union
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, ValidationError

from codeforms.fields import (
    CheckboxField,
    DateField,
    DateTimeField,
    EmailField,
    FileField,
    FormFieldBase,
    ListField,
    NumberField,
    ObjectListField,
    SelectField,
    SelectOption,
    TextField,
    TimeField,
    UrlField,
    ValidationRule,
    VisibilityRule,
)
from codeforms.forms import Form, _rule_holds
from codeforms.i18n import get_messages
from codeforms.submission import format_number

_MAX_DEPTH = 50
_MAX_NODES = 10_000  # las referencias pueden multiplicar un esquema chico
_FORMATS = {
    "email": EmailField,
    "uri": UrlField,
    "url": UrlField,
    "date": DateField,
    "date-time": DateTimeField,
    "time": TimeField,
}
_LIST_ITEMS = {"email": "email", "uri": "url", "url": "url", "date": "date"}
# No agregan reglas
_ANNOTATIONS = {
    "$schema", "$id", "$anchor", "$comment", "$defs", "definitions", "title",
    "description", "default", "examples", "example", "deprecated", "readOnly",
    "writeOnly", "type", "enum", "const", "additionalProperties",
    "unevaluatedProperties", "uniqueItems",
}  # fmt: skip
_TYPE_BY_KEYWORD = {
    "properties": "object",
    "items": "array",
    "minLength": "string",
    "maxLength": "string",
    "pattern": "string",
    "format": "string",
    "contentEncoding": "string",
    "minimum": "number",
    "maximum": "number",
    "exclusiveMinimum": "number",
    "exclusiveMaximum": "number",
    "multipleOf": "number",
}
_LIMITS = {
    "exclusiveMinimum": "gt",
    "minimum": "gte",
    "exclusiveMaximum": "lt",
    "maximum": "lte",
}
_EMPTY = [None, "", []]
_FILE_KEYWORDS = {"contentEncoding", "format", "contentMediaType", "maxLength"}
_MALFORMED = (ValidationError, ValueError, TypeError, OverflowError, re.error)


class SchemaIssue(BaseModel):
    path: str  # "items[].precio"; vacío si es del esquema completo
    code: str
    message: str
    severity: str = "error"


class SchemaResult(BaseModel):
    form: Optional[Form] = None  # None si hay errores
    errors: List[SchemaIssue]
    warnings: List[SchemaIssue]


class _Unsupported(ValueError):
    def __init__(self, code: str, **values: Any):
        super().__init__(code)
        self.code = code
        self.values = values


class _Node(NamedTuple):
    schema: Dict[str, Any]
    nullable: bool


def from_json_schema(
    schema: Union[str, dict],
    name: Optional[str] = None,
    action: Optional[str] = None,
    locale: Optional[str] = None,
) -> SchemaResult:
    """Convierte un JSON Schema de tipo ``object`` en un ``Form`` estricto."""
    return _Importer(locale).run(schema, name, action)


class _Importer:
    def __init__(self, locale: Optional[str]):
        self.messages = {**get_messages("en"), **get_messages(locale)}
        self.issues: List[SchemaIssue] = []
        self.root: Dict[str, Any] = {}
        self.namespace = ""
        self.nodes = 0

    def text(self, code: str, **values: Any) -> str:
        return self.messages[code].format(**values)

    def report(
        self, path: str, code: str, severity: str = "error", **values: Any
    ) -> None:
        self.issues.append(
            SchemaIssue(
                path=path,
                code=code,
                message=self.text(code, **values),
                severity=severity,
            )
        )

    def _malformed(self, path: str, error: Exception) -> None:
        detail: Any = error
        if isinstance(error, ValidationError):
            detail = error.errors()[0]["msg"]
        self.report(path, "schema.invalid_value", error=detail)

    def run(
        self, schema: Union[str, dict], name: Optional[str], action: Optional[str]
    ) -> SchemaResult:
        if isinstance(schema, str):
            try:
                schema = json.loads(schema)
            except (ValueError, RecursionError):
                schema = None
        form = None
        if not isinstance(schema, dict):
            self.report("", "schema.not_an_object")
        else:
            self.root = schema
            try:
                form = self._form(schema, name, action)
            except _Unsupported as error:
                self.report("", error.code, **error.values)
            except _MALFORMED as error:
                self._malformed("", error)
        errors = [issue for issue in self.issues if issue.severity == "error"]
        return SchemaResult(
            form=None if errors else form,
            errors=errors,
            warnings=[issue for issue in self.issues if issue.severity != "error"],
        )

    def _form(
        self, schema: Dict[str, Any], name: Optional[str], action: Optional[str]
    ) -> Optional[Form]:
        node = self._resolve(schema).schema
        name = name or _as_text(node.get("title")) or "form"
        self.namespace = f"json-schema:{name}:{action or ''}"
        if self._type(node) != "object" or not isinstance(node.get("properties"), dict):
            self.report("", "schema.not_an_object")
            return None
        fields = self._fields(node, "")
        if any(issue.severity == "error" for issue in self.issues):
            return None
        return Form(
            id=self._id(""), name=name, content=fields, action=action, strict=True
        )

    def _id(self, path: str) -> Any:
        return uuid5(NAMESPACE_URL, f"{self.namespace}:{path}")

    # --- Referencias y combinaciones ---

    def _resolve(self, schema: Any, seen: Tuple[str, ...] = ()) -> _Node:
        """Sigue ``$ref`` y junta ``allOf`` y "este tipo o null" en un solo esquema."""
        self.nodes += 1
        if self.nodes > _MAX_NODES or len(seen) > _MAX_DEPTH:
            raise _Unsupported("schema.too_complex")
        if not isinstance(schema, dict):
            raise _Unsupported("schema.unknown_type")
        node = dict(schema)
        nullable = False

        reference = node.pop("$ref", None)
        if reference is not None:
            if reference in seen:
                raise _Unsupported("schema.recursive")
            target = self._resolve(self._target(reference), (*seen, str(reference)))
            # El título de lo referido es el nombre de una clase, no el del campo
            base = {
                key: value for key, value in target.schema.items() if key != "title"
            }
            if not seen and schema is self.root:
                base = target.schema
            node = {**base, **node}
            nullable = target.nullable

        parts = node.get("allOf")
        if isinstance(parts, list):
            rest = []
            for part in parts:
                if isinstance(part, dict) and "if" in part:
                    rest.append(part)
                    continue
                inner = self._resolve(part, (*seen, ""))
                nullable = nullable or inner.nullable
                for key, value in inner.schema.items():
                    if key in ("title", "description", "default", "$defs"):
                        node.setdefault(key, value)
                    elif key == "properties" and isinstance(node.get(key), dict):
                        repeated = set(value) & set(node[key])
                        if any(value[k] != node[key][k] for k in repeated):
                            raise _Unsupported("schema.unsupported", keyword="allOf")
                        node[key] = {**node[key], **value}
                    elif key == "required" and isinstance(node.get(key), list):
                        node[key] = [*node[key], *value]
                    elif key == "allOf":
                        rest += value
                    elif node.get(key, value) != value:
                        raise _Unsupported("schema.unsupported", keyword="allOf")
                    else:
                        node[key] = value
            node.pop("allOf")
            if rest:
                node["allOf"] = rest

        for keyword in ("anyOf", "oneOf"):
            options = node.get(keyword)
            if not isinstance(options, list):
                continue
            del node[keyword]
            others = [option for option in options if not _is_null(option)]
            nullable = nullable or len(others) < len(options)
            if len(others) == 1:
                inner = self._resolve(others[0], (*seen, ""))
                nullable = nullable or inner.nullable
                node = {**inner.schema, **node}
                if "title" not in schema:
                    node.pop("title", None)
            elif others and all(isinstance(o, dict) and "const" in o for o in others):
                node["enum"] = [option["const"] for option in others]
                node["x-labels"] = [option.get("title") for option in others]
            else:
                raise _Unsupported("schema.unsupported", keyword=keyword)

        types = node.get("type")
        if isinstance(types, list):
            others = [kind for kind in types if kind != "null"]
            nullable = nullable or len(others) < len(types)
            if len(others) != 1:
                raise _Unsupported("schema.unsupported", keyword="type")
            node["type"] = others[0]
        return _Node(node, nullable)

    def _target(self, reference: Any) -> Any:
        if not isinstance(reference, str) or not reference.startswith("#"):
            raise _Unsupported("schema.reference", reference=reference)
        target: Any = self.root
        for part in reference[1:].split("/")[1:]:
            part = part.replace("~1", "/").replace("~0", "~")
            if not isinstance(target, dict) or part not in target:
                raise _Unsupported("schema.reference", reference=reference)
            target = target[part]
        return target

    @staticmethod
    def _type(node: Dict[str, Any]) -> Optional[str]:
        kind = node.get("type")
        if isinstance(kind, str):
            return kind
        values = _choices(node)
        if values:
            is_boolean = all(isinstance(value, bool) for value in values)
            return "boolean" if is_boolean else "string"
        for keyword, implied in _TYPE_BY_KEYWORD.items():
            if keyword in node:
                return implied
        return None

    # --- Campos ---

    def _fields(self, node: Dict[str, Any], prefix: str) -> List[FormFieldBase]:
        required = _names(node.get("required"))
        properties = dict(node["properties"])
        conditions = self._conditions(node, prefix, properties, required)
        fields = []
        for name, schema in properties.items():
            path = prefix + name
            try:
                field = self._field(name, path, schema, name in required)
                rules = conditions.get(name)
                if rules:
                    field.visible_when = rules
                    field.required = True
                fields.append(field)
            except _Unsupported as error:
                self.report(path, error.code, **error.values)
            except _MALFORMED as error:
                self._malformed(path, error)
        for name in required:
            if name not in properties:
                self.report(prefix + name, "schema.missing_property")
        self._ignored(
            node, prefix.rstrip("."), {"properties", "required", *_CONDITIONS}
        )
        return fields

    def _field(
        self, name: str, path: str, schema: Any, required: bool
    ) -> FormFieldBase:
        node, nullable = self._resolve(schema)
        kind = self._type(node)
        default = node.get("default")
        common: Dict[str, Any] = {
            "id": self._id(path),
            "name": name,
            "label": _as_text(node.get("title")) or name,
            "help_text": _as_text(node.get("description")),
            "required": required and not nullable,
            "readonly": node.get("readOnly") is True,
            "default_value": default,
        }
        if kind == "boolean":
            return self._boolean(node, path, common)
        if _choices(node):
            return self._select(node, path, common)
        if kind == "string":
            return self._string(node, path, common)
        if kind in ("number", "integer"):
            return self._number(node, path, common, kind == "integer")
        if kind == "array":
            return self._array(node, path, common)
        if kind == "object":
            raise _Unsupported("schema.nested_object")
        raise _Unsupported("schema.unknown_type")

    def _ignored(self, node: Dict[str, Any], path: str, known: Set[str]) -> None:
        for keyword in node:
            if keyword not in known | _ANNOTATIONS and not keyword.startswith("x-"):
                self.report(path, "schema.ignored", "warning", keyword=keyword)

    def _boolean(
        self, node: Dict[str, Any], path: str, common: Dict[str, Any]
    ) -> FormFieldBase:
        self._ignored(node, path, set())
        values = _choices(node)
        # Una casilla siempre envía sí o no: solo es obligatoria si tiene que ser "sí"
        common["required"] = common["required"] and values == [True]
        if values == [False]:
            raise _Unsupported("schema.unsupported", keyword="const")
        return CheckboxField(**common)

    def _select(
        self, node: Dict[str, Any], path: str, common: Dict[str, Any], **extra: Any
    ) -> FormFieldBase:
        values = _choices(node)
        labels = node.get("x-labels") or [None] * len(values)
        if any(isinstance(value, (dict, list)) for value in values):
            raise _Unsupported("schema.unsupported", keyword="enum")
        if not all(isinstance(value, str) for value in values if value is not None):
            self.report(path, "schema.options_as_text", "warning")
        if None in values:
            common["required"] = False
        if common["default_value"] is not None and not extra:
            common["default_value"] = _option(common["default_value"])
        options: Dict[str, SelectOption] = {}
        for value, label in zip(values, labels):
            if value is not None:
                text = _option(value)
                options.setdefault(
                    text, SelectOption(value=text, label=_as_text(label) or text)
                )
        if not extra:
            self._ignored(node, path, set())
        return SelectField(**common, options=list(options.values()), **extra)

    def _string(
        self, node: Dict[str, Any], path: str, common: Dict[str, Any]
    ) -> FormFieldBase:
        known = {"minLength", "maxLength", "pattern", "format"}
        if node.get("contentEncoding") == "base64" or node.get("format") == "binary":
            self._ignored(node, path, _FILE_KEYWORDS)
            common["default_value"] = None
            return FileField(**common, **_file_limits(node))
        self._ignored(node, path, known)

        name = node.get("format")
        field_class = (
            _FORMATS.get(name, TextField) if isinstance(name, str) else TextField
        )
        if name is not None and field_class is TextField:
            self.report(path, "schema.format", "warning", format=name)
        lengths = {
            "minlength": _as_int(node.get("minLength")),
            "maxlength": _as_int(node.get("maxLength")),
        }
        pattern = node.get("pattern")
        rules = []
        if pattern is not None:
            re.compile(pattern)
            # TextField.pattern se controla desde el principio del texto; una regla, en
            # cualquier parte, como en JSON Schema
            if field_class is TextField and pattern[:1] == "^" and "|" not in pattern:
                common["pattern"] = pattern
            else:
                message = self.text("text.pattern_mismatch")
                rules.append(
                    ValidationRule(type="regex", value=pattern, message=message)
                )
        if field_class in (TextField, UrlField):
            common.update(lengths)
        else:
            rules += [
                ValidationRule(
                    type=rule,
                    value=value,
                    message=self.text(f"text.{rule}", **{rule[:3]: value}),
                )
                for rule, value in lengths.items()
                if value is not None
            ]
        if common["default_value"] == "":
            common["default_value"] = None
        return field_class(**common, validation_rules=rules)

    def _number(
        self, node: Dict[str, Any], path: str, common: Dict[str, Any], is_integer: bool
    ) -> FormFieldBase:
        self._ignored(node, path, {*_LIMITS, "multipleOf"})
        minimum, above = node.get("minimum"), node.get("exclusiveMinimum")
        maximum, below = node.get("maximum"), node.get("exclusiveMaximum")
        # En el borrador 4 eran un sí o no sobre el otro límite
        if isinstance(above, bool):
            minimum, above = (None, minimum) if above else (minimum, None)
        if isinstance(below, bool):
            maximum, below = (None, maximum) if below else (maximum, None)

        step = node.get("multipleOf")
        if step is not None and _fraction(step) <= 0:
            raise _Unsupported("schema.unsupported", keyword="multipleOf")
        if is_integer:
            if step is None:
                step = 1
            elif _fraction(step).denominator != 1:  # múltiplos de 0.5 que sean enteros
                step = _fraction(step).numerator
        if step is not None and minimum is not None:
            # El formulario cuenta los pasos desde el mínimo, y JSON Schema desde cero
            size = _fraction(step)
            minimum = float(ceil(_fraction(minimum) / size) * size)
        rules = [
            ValidationRule(
                type=rule,
                value=value,
                message=self.text(f"number.{rule}", limit=format_number(value)),
            )
            for rule, value in (("gt", above), ("lt", below))
            if value is not None
        ]
        return NumberField(
            **common,
            min_value=minimum,
            max_value=maximum,
            step=step,
            validation_rules=rules,
        )

    def _array(
        self, node: Dict[str, Any], path: str, common: Dict[str, Any]
    ) -> FormFieldBase:
        self._ignored(node, path, {"items", "minItems", "maxItems"})
        if "items" not in node:
            raise _Unsupported("schema.unknown_type")
        if common["default_value"] == []:
            common["default_value"] = None
        minimum, maximum = _as_int(node.get("minItems")), _as_int(node.get("maxItems"))
        items, _ = self._resolve(node["items"])
        kind = self._type(items)
        inner = f"{path}[]"

        if _choices(items) and kind != "boolean":
            if isinstance(common["default_value"], list):
                common["default_value"] = [_option(v) for v in common["default_value"]]
            self._ignored(items, inner, set())
            limits = {"min_selected": minimum or None, "max_selected": maximum}
            return self._select(items, inner, common, multiple=True, **limits)

        limits = {"min_items": minimum or None, "max_items": maximum}
        if kind == "object":
            if not isinstance(items.get("properties"), dict):
                raise _Unsupported("schema.nested_object")
            if "[]" in path:
                raise _Unsupported("schema.nested_list")
            fields = self._fields(items, f"{inner}.")
            return ObjectListField(**common, **limits, fields=fields)

        if kind == "string" and items.get("contentEncoding") == "base64":
            if minimum and not (minimum == 1 and common["required"]):
                self.report(path, "schema.ignored", "warning", keyword="minItems")
            self._ignored(items, inner, _FILE_KEYWORDS)
            common["default_value"] = None
            return FileField(
                **common, **_file_limits(items), multiple=True, max_files=maximum
            )

        if kind not in ("string", "number", "integer"):
            raise _Unsupported("schema.nested_list")
        item_type, known = "text", set()
        if kind != "string":
            item_type = "number"
            if kind == "integer":
                self.report(inner, "schema.integer_items", "warning")
        elif items.get("format") in _LIST_ITEMS:
            item_type, known = _LIST_ITEMS[items["format"]], {"format"}
        self._ignored(items, inner, known)
        return ListField(**common, **limits, item_type=item_type)

    # --- Condiciones ---

    def _conditions(
        self,
        node: Dict[str, Any],
        prefix: str,
        properties: Dict[str, Any],
        required: Set[str],
    ) -> Dict[str, List[VisibilityRule]]:
        """Los campos que solo son obligatorios a veces, y cuándo.

        Un formulario no tiene "obligatorio si": el campo se muestra solo en ese caso. Las
        propiedades que declara un ``then`` se agregan a ``properties``.
        """
        found: List[Tuple[List[VisibilityRule], Set[str]]] = []
        blocks = node.get("allOf") or []
        if not isinstance(blocks, list) or not all(isinstance(b, dict) for b in blocks):
            raise _Unsupported("schema.unsupported", keyword="allOf")
        blocks = list(blocks)
        if "if" in node:
            blocks.append(
                {key: node[key] for key in ("if", "then", "else") if key in node}
            )
        path = prefix.rstrip(".")
        for block in blocks:
            then = block.get("then") or {}
            other = block.get("else") or {}
            if not isinstance(then, dict) or not isinstance(other, dict):
                raise _Unsupported("schema.unsupported", keyword="if")
            declared = then.get("properties")
            declared = declared if isinstance(declared, dict) else {}
            if other.get("properties"):
                raise _Unsupported("schema.unsupported", keyword="else")
            rules = self._rules(block.get("if"), properties)
            names = _names(then.get("required"))
            simple = set(then) <= {"properties", "required"} and not other
            if rules is None or not simple:
                if set(declared) - set(properties):
                    raise _Unsupported("schema.unsupported", keyword="if")
                self.report(path, "schema.condition_ignored", "warning")
                if rules is None:
                    continue
            for name, schema in declared.items():
                if name in properties:
                    self.report(prefix + name, "schema.condition_ignored", "warning")
                    continue
                properties[name] = schema
                if name not in names:
                    # Se muestra solo en ese caso, pero sin ser obligatorio
                    raise _Unsupported("schema.optional_in_then", name=name)
            found.append((rules, names))

        for keyword in ("dependentRequired", "dependencies"):
            dependent = node.get(keyword)
            for name, names in (
                dependent if isinstance(dependent, dict) else {}
            ).items():
                if not isinstance(names, list) or name not in properties:
                    self.report(path, "schema.ignored", "warning", keyword=keyword)
                    continue
                rule = VisibilityRule(field=name, operator="is_not_empty")
                found.append(([rule], _names(names)))

        result: Dict[str, List[VisibilityRule]] = {}
        repeated: Set[str] = set()
        for rules, names in found:
            for name in names - required:
                if name in result:
                    # En cualquiera de los dos casos
                    if len(rules) == 1 and len(result[name]) == 1:
                        both = [
                            *_alternatives(result[name][0]),
                            *_alternatives(rules[0]),
                        ]
                        result[name] = [VisibilityRule(any_of=both)]
                    else:
                        repeated.add(name)
                else:
                    result[name] = rules
        for name in sorted(repeated):
            del result[name]
            self.report(prefix + name, "schema.condition_ignored", "warning")
        original = node.get("properties") or {}
        for name in result:
            if name in original:
                self.report(prefix + name, "schema.shown_when_required", "warning")
        return result

    def _rules(
        self, condition: Any, properties: Dict[str, Any]
    ) -> Optional[List[VisibilityRule]]:
        """La condición de un ``if`` como reglas de visibilidad; None si no se puede."""
        if not isinstance(condition, dict):
            return None
        rules: List[VisibilityRule] = []
        present = _names(condition.get("required"))
        for keyword, value in condition.items():
            if keyword == "required" or keyword in ("title", "description", "$comment"):
                continue
            if keyword in ("allOf", "anyOf") and isinstance(value, list) and value:
                parts = [self._rules(part, properties) for part in value]
                if None in parts:
                    return None
                if keyword == "allOf":
                    rules += [rule for part in parts for rule in part]
                elif all(len(part) == 1 for part in parts):
                    options = [o for part in parts for o in _alternatives(part[0])]
                    rules.append(VisibilityRule(any_of=options))
                else:
                    return None
            elif keyword == "properties" and isinstance(value, dict):
                for name, matcher in value.items():
                    rule = _rule(name, matcher)
                    if name not in properties or rule is None:
                        return None
                    rules += self._when_absent(rule, properties, name in present)
                    present.discard(name)
            else:
                return None
        for name in sorted(present):  # solo pide que esté
            if name not in properties:
                return None
            if not self._is_checkbox(properties[name]):
                rules.append(VisibilityRule(field=name, operator="is_not_empty"))
        return rules or None

    def _is_checkbox(self, schema: Any) -> bool:
        try:
            return self._type(self._resolve(schema).schema) == "boolean"
        except _Unsupported:
            return False

    def _when_absent(
        self, rule: VisibilityRule, properties: Dict[str, Any], is_required: bool
    ) -> List[VisibilityRule]:
        """Una condición de JSON Schema se cumple si falta el campo, salvo que lo exija."""
        if self._is_checkbox(properties[rule.field]):
            return [rule]  # una casilla siempre tiene valor
        holds = _rule_holds(rule, {})
        if holds and is_required:
            return [rule, VisibilityRule(field=rule.field, operator="is_not_empty")]
        if not holds and not is_required:
            empty = VisibilityRule(field=rule.field, operator="is_empty")
            return [VisibilityRule(any_of=[rule, empty])]
        return [rule]


_CONDITIONS = {"allOf", "if", "then", "else", "dependentRequired", "dependencies"}


def _rule(name: str, matcher: Any) -> Optional[VisibilityRule]:
    """La regla que equivale al esquema de un valor. Es lo inverso de
    ``schema_conditions._matcher``."""
    if not isinstance(matcher, dict):
        return None
    schema = {key: value for key, value in matcher.items() if key != "type"}
    if len(schema) != 1:
        return None
    ((keyword, value),) = schema.items()

    def rule(operator: str, expected: Any = None) -> VisibilityRule:
        return VisibilityRule(field=name, operator=operator, value=expected)

    if keyword == "const":
        return rule("equals", value)
    if keyword == "enum" and isinstance(value, list):
        return rule("is_empty") if value == _EMPTY else rule("in", value)
    if keyword in _LIMITS and _is_number(value):
        return rule(_LIMITS[keyword], value)
    if keyword == "contains" and isinstance(value, dict) and set(value) == {"const"}:
        return rule("contains", value["const"])
    if keyword == "anyOf" and isinstance(value, list) and len(value) == 2:
        inner = _rule(name, value[1])
        if (
            inner
            and inner.operator == "contains"
            and value[0] == {"const": inner.value}
        ):
            return inner
        return None
    if keyword == "not":
        inner = _rule(name, value)
        opposite = {
            "equals": "not_equals",
            "in": "not_in",
            "contains": "not_contains",
            "is_empty": "is_not_empty",
        }
        if inner and inner.operator in opposite:
            return rule(opposite[inner.operator], inner.value)
    return None


def _alternatives(rule: VisibilityRule) -> List[VisibilityRule]:
    return rule.any_of or [rule]


def _choices(node: Dict[str, Any]) -> List[Any]:
    if "const" in node:
        return [node["const"]]
    values = node.get("enum")
    return values if isinstance(values, list) else []


def _names(value: Any) -> Set[str]:
    return (
        {n for n in value if isinstance(n, str)} if isinstance(value, list) else set()
    )


def _is_null(schema: Any) -> bool:
    return isinstance(schema, dict) and (
        schema.get("type") == "null" or ("const" in schema and schema["const"] is None)
    )


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _fraction(value: Any) -> Fraction:
    if not _is_number(value):
        raise ValueError(repr(value))
    return Fraction(str(value))


def _as_int(value: Any) -> Optional[int]:
    if value is None:
        return None
    if not _is_number(value) or value < 0:
        raise ValueError(repr(value))
    return int(value)


def _as_text(value: Any) -> Optional[str]:
    return value if isinstance(value, str) and value else None


def _option(value: Any) -> str:
    return str(value).lower() if isinstance(value, bool) else str(value)


def _file_limits(node: Dict[str, Any]) -> Dict[str, Any]:
    length = _as_int(node.get("maxLength"))
    is_base64 = node.get("contentEncoding") == "base64"
    if length is not None and is_base64:
        length = length // 4 * 3
    return {"accept": _as_text(node.get("contentMediaType")), "max_size": length}

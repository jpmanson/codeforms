"""Importa formularios de form-js (los ``.form`` de Camunda Modeler).

    result = from_formjs(schema, locale="es")
    if result.form is None:
        for issue in result.errors: ...

Lo que no tiene equivalente se informa en vez de perderse: es un error si cambia lo que el
usuario carga o ve, y una advertencia si es un detalle. El resultado es siempre el mismo para
el mismo ``.form``, incluidos los identificadores.
"""

import json
import re
from datetime import date, datetime, time
from typing import Any, Dict, List, Optional, Set, Union
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, ValidationError

from codeforms.feel import (
    DateText,
    FeelError,
    OptionText,
    null_source,
    referenced_fields,
    visible_unless,
)
from codeforms.fields import (
    CheckboxField,
    CheckboxGroupField,
    ContentField,
    DateField,
    DateTimeField,
    EmailField,
    FieldComparison,
    FieldGroup,
    FileField,
    FormFieldBase,
    NumberField,
    ObjectListField,
    RadioField,
    SelectField,
    SelectOption,
    TextareaField,
    TextField,
    TimeField,
    UrlField,
    ValidationRule,
    VisibilityRule,
    comparison_problem,
)
from codeforms.forms import Form
from codeforms.i18n import get_messages
from codeforms.submission import is_multiple

PHONE_PATTERN = r"^\+[0-9]{7,15}$"
_KEY = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
# Cómo se escribe cada operador en la propiedad ``compare_with``
COMPARISONS = {
    ">": "gt",
    ">=": "gte",
    "<": "lt",
    "<=": "lte",
    "=": "equals",
    "!=": "not_equals",
}
_COMPARISON = re.compile(rf"(>=|<=|!=|>|<|=)\s*({_KEY.pattern})")
_MAX_DEPTH = 50  # componentes dentro de componentes
# Propiedades personalizadas que completan lo que form-js no tiene; el resto va a attributes
_OWN_PROPERTIES = {
    "placeholder",
    "rows",
    "type",
    "compare_with",
    "compare_message",
}
# Cambian el resultado y no tienen equivalente
_UNSUPPORTED = ("valuesKey", "valuesExpression", "path")
_IGNORED = ("disallowPassedDates",)


class FormJsIssue(BaseModel):
    component_id: Optional[str] = None
    key: Optional[str] = None
    code: str
    message: str
    severity: str = "error"


class FormJsResult(BaseModel):
    form: Optional[Form] = None  # None si hay errores
    errors: List[FormJsIssue]
    warnings: List[FormJsIssue]


def from_formjs(
    schema: Union[str, dict],
    name: Optional[str] = None,
    action: Optional[str] = None,
    locale: Optional[str] = None,
) -> FormJsResult:
    """Convierte un formulario de form-js en un ``Form`` estricto."""
    return _Importer(locale).run(schema, name, action)


class _Importer:
    def __init__(self, locale: Optional[str]):
        self.messages = {**get_messages("en"), **get_messages(locale)}
        self.issues: List[FormJsIssue] = []
        self.namespace = ""
        self.notes: Set[str] = set()
        self.hides: List[Any] = []  # (componente, expresión) sin revisar

    def text(self, code: str, **values: Any) -> str:
        return self.messages[code].format(**values)

    def report(
        self, component: dict, code: str, severity: str = "error", **values: Any
    ) -> None:
        self.issues.append(
            FormJsIssue(
                component_id=_as_text(component.get("id")),
                key=_as_text(component.get("key") or component.get("path")),
                code=code,
                message=self.text(code, **values),
                severity=severity,
            )
        )

    def run(
        self, schema: Union[str, dict], name: Optional[str], action: Optional[str]
    ) -> FormJsResult:
        if isinstance(schema, str):
            try:
                schema = json.loads(schema)
            except (ValueError, RecursionError):
                schema = None
        if not isinstance(schema, dict) or not _is_component_list(
            schema.get("components")
        ):
            self.report({}, "formjs.not_a_form")
            return self._result(None)

        form_id = str(schema.get("id") or name or "form")
        self.namespace = f"form-js:{form_id}:{action or ''}"
        content = self._content(self._clean(schema["components"]), [], 0)
        fields = []  # un object-list también tiene ``fields``, pero es un campo
        for item in content:
            fields += item.fields if isinstance(item, FieldGroup) else [item]
        self._check_keys(fields)
        self._check_conditions(fields)
        self._check_comparisons(fields)
        self._check_null(fields)
        if any(issue.severity == "error" for issue in self.issues):
            return self._result(None)
        return self._result(
            Form(
                id=self._id("form"),
                name=name or form_id,
                content=content,
                action=action,
                strict=True,
            )
        )

    def _result(self, form: Optional[Form]) -> FormJsResult:
        return FormJsResult(
            form=form,
            errors=[i for i in self.issues if i.severity == "error"],
            warnings=[i for i in self.issues if i.severity != "error"],
        )

    def _id(self, name: str) -> Any:
        return uuid5(NAMESPACE_URL, f"{self.namespace}:{name}")

    # --- Estructura ---

    def _clean(self, components: List[dict], depth: int = 0) -> List[dict]:
        """Informa y descarta lo que no tiene la forma esperada, para no fallar después."""
        result = []
        for component in components:
            component = dict(component)
            for name in ("conditional", "validate", "properties", "appearance"):
                if component.get(name) is not None and not isinstance(
                    component[name], dict
                ):
                    self._malformed(component, name)
                    component[name] = None
            if component.get("values") is not None and not _is_component_list(
                component["values"]
            ):
                self._malformed(component, "values")
                component["values"] = None
            if component.get("type") is not None and not isinstance(
                component["type"], str
            ):
                self._malformed(component, "type")
                continue
            children = component.get("components")
            if _is_component_list(children):
                if depth >= _MAX_DEPTH:
                    self._malformed(component, "components")
                    children = []
                component["components"] = self._clean(children, depth + 1)
            result.append(component)
        return result

    def _malformed(self, component: dict, name: str) -> None:
        self.report(component, "formjs.invalid_value", error=f"'{name}'")

    def _content(
        self, components: List[dict], inherited: List[VisibilityRule], depth: int
    ) -> List[Any]:
        """Los grupos quedan como FieldGroup. Uno dentro de otro se muestra como subtítulo."""
        content: List[Any] = []
        for component in components:
            rules = inherited + self._visibility(component)
            if component.get("type") != "group":
                field = self._field(component, rules)
                if field is not None:
                    content.append(field)
                continue

            self._check_common(component)
            title = str(component.get("label") or "")
            if not _is_component_list(component.get("components")):
                self.report(component, "formjs.not_a_form")
                continue
            inner = self._content(component["components"], rules, depth + 1)
            if depth:
                if title:
                    content.append(self._note(component, f"### {title}", rules))
                content += inner
            elif inner:
                content.append(
                    FieldGroup(
                        id=self._id(f"group:{component.get('id')}"),
                        title=title,
                        fields=inner,
                    )
                )
        return content

    def _check_keys(self, fields: List[FormFieldBase]) -> None:
        seen = set()
        for field in fields:
            if field.name in seen:
                self.report({"key": field.name}, "formjs.key_repeated", key=field.name)
            seen.add(field.name)
            if isinstance(field, ObjectListField):
                self._check_keys(field.fields)

    # --- Condiciones ---

    def _visibility(
        self, component: dict, in_list: bool = False
    ) -> List[VisibilityRule]:
        expression = (component.get("conditional") or {}).get("hide")
        if not expression:
            return []
        try:
            rules = visible_unless(str(expression), in_list)
            self.hides.append((component, str(expression)))
            return rules
        except FeelError as error:
            if error.key == "feel.outside":
                self.report(component, "formjs.condition_in_list", key=error.token)
                return []
            detail = self.text(error.key, token=error.token)
            self.report(component, "formjs.condition_invalid", error=detail)
            return []

    def _check_conditions(self, fields: List[FormFieldBase]) -> None:
        by_name = {f.name: f for f in fields if not isinstance(f, ContentField)}
        for field in fields:
            for name in referenced_fields(field.visible_when or []):
                source = by_name.get(name)
                where = {"key": field.name}
                if source is None:
                    self.report(where, "formjs.condition_unknown", key=name)
                elif source.readonly:
                    self.report(where, "formjs.condition_readonly", key=name)
            for rule in field.visible_when or []:
                _match_option_types(rule, by_name)
            if isinstance(field, ObjectListField):
                self._check_conditions(field.fields)

    def _comparisons(
        self, component: dict, properties: dict
    ) -> Optional[List[FieldComparison]]:
        """La propiedad ``compare_with``, como ``>= desde`` o ``> a, <= b``."""
        text = _as_text(properties.get("compare_with"))
        if text is None:
            return None
        rules = []
        for part in text.split(","):
            match = _COMPARISON.fullmatch(part.strip())
            if not match:
                self.report(component, "formjs.comparison_invalid", value=part.strip())
                return None
            rules.append(
                FieldComparison(
                    operator=COMPARISONS[match.group(1)],
                    field=match.group(2),
                    message=_as_text(properties.get("compare_message")),
                )
            )
        return rules

    def _check_comparisons(self, fields: List[FormFieldBase]) -> None:
        for field in fields:
            for rule in field.compare_with or []:
                problem = comparison_problem(field, rule, fields)
                if problem:
                    detail = self.text(problem, name=field.name, other=rule.field)
                    self.report(
                        {"key": field.name}, "formjs.invalid_value", error=detail
                    )
                    field.compare_with = None  # el formulario no se podría crear
                    break

    def _check_null(
        self, fields: List[FormFieldBase], start: int = 0, in_list: bool = False
    ) -> None:
        """Una condición que da null oculta el campo o no según la versión de form-js.
        Revisa las encontradas desde ``start``, que usan esos campos."""
        found, self.hides[start:] = self.hides[start:], []
        by_name = {f.name: f for f in fields if not isinstance(f, ContentField)}
        kinds = {name: value_kind(field) for name, field in by_name.items()}
        for name, field in by_name.items():
            if hasattr(field, "options") and not is_multiple(field):
                kinds[name] = OptionText
            elif isinstance(field, (DateField, DateTimeField, TimeField)):
                kinds[name] = DateText
        nullable = {name for name, field in by_name.items() if _starts_null(field)}
        for component, expression in found:
            try:
                name = null_source(expression, kinds, nullable, in_list)
            except KeyError:  # usa un campo que no existe: ya se informó
                continue
            if name:
                self.report(component, "formjs.condition_null", "warning", key=name)

    # --- Campos ---

    def _check_common(self, component: dict) -> None:
        for name in _UNSUPPORTED:
            if component.get(name) and not (
                name == "path" and component.get("type") == "dynamiclist"
            ):
                self.report(component, "formjs.unsupported_property", property=name)
        for name in _IGNORED:
            if component.get(name):
                self.report(
                    component, "formjs.ignored_property", "warning", property=name
                )
        validate = component.get("validate") or {}
        values = {
            k: v for k, v in component.items() if k not in ("conditional", "properties")
        }
        for name, value in {**values, **validate}.items():
            if isinstance(value, str) and (
                value.startswith("=") or ("{{" in value and "}}" in value)
            ):
                self.report(component, "formjs.expression", property=name)

    def _note(
        self, component: dict, text: str, rules: List[VisibilityRule]
    ) -> ContentField:
        base = re.sub(r"\W", "_", str(component.get("id") or component.get("type")))
        key, count = base, 1
        while key in self.notes:
            count += 1
            key = f"{base}_{count}"
        self.notes.add(key)
        return ContentField(
            id=self._id(f"content:{key}"),
            name=f"_content_{key}",
            content=text,
            visible_when=rules or None,
        )

    def _field(
        self, component: dict, rules: List[VisibilityRule], prefix: str = ""
    ) -> Optional[FormFieldBase]:
        kind = component.get("type")
        if kind in ("spacer", "button"):  # los botones son las acciones de la tarea
            return None
        self._check_common(component)
        if kind == "text":
            return self._note(component, str(component.get("text") or ""), rules)
        if kind == "separator":
            return self._note(component, "---", rules)

        builder = _BUILDERS.get(kind)
        if builder is None:
            self.report(component, "formjs.unsupported_component", type=kind)
            return None

        key = _as_text(component.get("path" if kind == "dynamiclist" else "key"))
        if not key:
            self.report(component, "formjs.key_missing")
            return None
        if not _KEY.fullmatch(key):
            self.report(component, "formjs.key_invalid", key=key)
            return None

        properties = component.get("properties") or {}
        validate = component.get("validate") or {}
        appearance = component.get("appearance") or {}
        for name in ("prefixAdorner", "suffixAdorner"):
            if appearance.get(name):
                self.report(
                    component, "formjs.ignored_property", "warning", property=name
                )
        common: Dict[str, Any] = {
            "id": self._id(prefix + key),
            "name": key,
            "label": _as_text(
                component.get("label")
                or component.get("dateLabel")
                or component.get("timeLabel")
            )
            or key,
            "help_text": _as_text(component.get("description")),
            "required": bool(validate.get("required")),
            "readonly": bool(component.get("readonly") or component.get("disabled")),
            "placeholder": _as_text(properties.get("placeholder")),
            "attributes": {
                k: v for k, v in properties.items() if k not in _OWN_PROPERTIES
            },
            "visible_when": rules or None,
            "compare_with": self._comparisons(component, properties),
        }
        try:
            return builder(self, component, common, validate, properties)
        except (ValidationError, ValueError, TypeError, re.error) as error:
            detail = (
                error.errors()[0]["msg"]
                if isinstance(error, ValidationError)
                else error
            )
            self.report(component, "formjs.invalid_value", error=detail)
            return None

    def _text(self, component, common, validate, properties):
        pattern = validate.get("pattern")
        kind = validate.get("validationType")
        common["default_value"] = component.get("defaultValue") or None
        rules = []
        if pattern:
            re.compile(pattern)
            message = validate.get("patternErrorMessage")
            rules.append((pattern, message or self.text("text.pattern_mismatch")))
        if kind == "phone":
            rules.append((PHONE_PATTERN, self.text("text.pattern_mismatch")))
        common["validation_rules"] = [
            ValidationRule(type="regex", value=value, message=message)
            for value, message in rules
        ]
        lengths = {
            "minlength": _as_int(validate.get("minLength")),
            "maxlength": _as_int(validate.get("maxLength")),
        }
        if component["type"] == "textarea":
            return TextareaField(
                **common, **lengths, rows=_as_int(properties.get("rows")) or 3
            )
        if properties.get("type") == "url":
            return UrlField(**common, **lengths)
        if kind == "email":
            common["validation_rules"] += [
                ValidationRule(
                    type=name,
                    value=value,
                    message=self.text(f"text.{name}", **{name[:3]: value}),
                )
                for name, value in lengths.items()
                if value is not None
            ]
            return EmailField(**common)
        return TextField(**common, **lengths)

    def _number(self, component, common, validate, properties):
        digits = _as_int(component.get("decimalDigits"))
        step = component.get("increment")
        if step in (None, "") and digits is not None:
            step = 10**-digits
        default = component.get("defaultValue")
        return NumberField(
            **common,
            default_value=None if default == "" else default,
            min_value=_or_none(validate.get("min")),
            max_value=_or_none(validate.get("max")),
            step=_or_none(step),
        )

    def _datetime(self, component, common, validate, properties):
        subtype = component.get("subtype") or "date"
        common["default_value"] = component.get("defaultValue") or None
        if subtype == "datetime":
            return DateTimeField(**common)
        return TimeField(**common) if subtype == "time" else DateField(**common)

    def _checkbox(self, component, common, validate, properties):
        return CheckboxField(**common, checked=component.get("defaultValue") is True)

    def _options(self, component) -> List[SelectOption]:
        default = component.get("defaultValue")
        chosen = {str(v) for v in (default if isinstance(default, list) else [default])}
        options, seen = [], set()
        for item in component.get("values") or []:
            value = _as_text(item.get("value"))
            if value is None:
                continue
            if value in seen:
                self.report(component, "formjs.option_repeated", value=value)
            seen.add(value)
            options.append(
                SelectOption(
                    value=value,
                    label=str(item.get("label") or value),
                    selected=value in chosen,
                )
            )
        dynamic = component.get("valuesKey") or component.get("valuesExpression")
        if not options and not dynamic:
            self.report(component, "formjs.no_options")
        return options

    def _select(self, component, common, validate, properties):
        multiple = component["type"] == "taglist"
        return SelectField(
            **common, options=self._options(component), multiple=multiple
        )

    def _radio(self, component, common, validate, properties):
        return RadioField(**common, options=self._options(component))

    def _checklist(self, component, common, validate, properties):
        return CheckboxGroupField(**common, options=self._options(component))

    def _file(self, component, common, validate, properties):
        return FileField(
            **common,
            accept=_as_text(component.get("accept")),
            multiple=bool(component.get("multiple")),
        )

    def _list(self, component, common, validate, properties):
        children = component.get("components")
        if not _is_component_list(children):
            raise ValueError(self.text("formjs.not_a_form"))
        fields = []
        start = len(self.hides)
        self._list_fields(children, f"{common['name']}.", fields, [])
        self._check_null(fields, start, in_list=True)
        self._check_comparisons(fields)
        if component.get("allowAddRemove") is False:
            self.report(
                component, "formjs.unsupported_property", property="allowAddRemove"
            )
        rows = _as_int(component.get("defaultRepetitions")) or 0
        return ObjectListField(
            **common, fields=fields, default_value=[{}] * rows or None
        )

    def _list_fields(
        self,
        components: List[dict],
        prefix: str,
        fields: List[FormFieldBase],
        inherited: List[VisibilityRule],
    ) -> None:
        """Los grupos no existen dentro de una fila: quedan su título y sus campos."""
        for child in components:
            rules = inherited + self._visibility(child, in_list=True)
            if child.get("type") in ("dynamiclist", "filepicker"):
                self.report(child, "formjs.unsupported_component", type=child["type"])
            elif child.get("type") == "group":
                self._check_common(child)
                if not _is_component_list(child.get("components")):
                    self.report(child, "formjs.not_a_form")
                    continue
                if child.get("label"):
                    fields.append(self._note(child, f"### {child['label']}", rules))
                self._list_fields(child["components"], prefix, fields, rules)
            else:
                field = self._field(child, rules, prefix)
                if field is not None:
                    fields.append(field)


_BUILDERS = {
    "textfield": _Importer._text,
    "textarea": _Importer._text,
    "number": _Importer._number,
    "datetime": _Importer._datetime,
    "checkbox": _Importer._checkbox,
    "select": _Importer._select,
    "taglist": _Importer._select,
    "radio": _Importer._radio,
    "checklist": _Importer._checklist,
    "filepicker": _Importer._file,
    "dynamiclist": _Importer._list,
}


def _match_option_types(rule: VisibilityRule, fields: Dict[str, FormFieldBase]) -> None:
    """Las opciones son siempre texto: ``nivel = 1`` se compara con "1"."""
    for alternative in rule.any_of or []:
        _match_option_types(alternative, fields)
    if hasattr(fields.get(rule.field), "options") and rule.value is not None:
        if isinstance(rule.value, list):
            rule.value = [_as_text(value) for value in rule.value]
        else:
            rule.value = _as_text(rule.value)


def value_kind(field: FormFieldBase) -> type:
    """El tipo del valor en form-js."""
    if is_multiple(field):
        return list
    if isinstance(field, NumberField):
        return float
    for kind, value in (
        (DateField, date),
        (DateTimeField, datetime),
        (TimeField, time),
    ):
        if isinstance(field, kind):
            return value
    return bool if isinstance(field, CheckboxField) else str


def _starts_null(field: FormFieldBase) -> bool:
    """En form-js un campo sin completar vale null, salvo los textos, las casillas y las
    selecciones múltiples; oculto, cualquiera."""
    texts = (TextField, EmailField, UrlField, TextareaField, CheckboxField)
    return bool(field.visible_when) or not (
        isinstance(field, texts) or is_multiple(field)
    )


def _is_component_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, dict) for item in value)


def _or_none(value: Any) -> Any:
    return None if value == "" else value


def _as_int(value: Any) -> Optional[int]:
    return None if value in (None, "") else int(value)


def _as_text(value: Any) -> Optional[str]:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return str(value).lower()
    return str(value)

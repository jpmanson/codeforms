"""Exporta un formulario a form-js, para abrirlo en Camunda Modeler. Es lo inverso de
``from_formjs``.

    result = to_formjs(form)
    if result.output is None:
        for issue in result.errors: ...

Es un error lo que cambiaría los datos o lo que se ve, y una advertencia una regla que
form-js no controla.
"""

import re
from decimal import Decimal
from fractions import Fraction
from typing import Any, Dict, List, Optional, Set

from pydantic import BaseModel

from codeforms.feel import hidden_unless
from codeforms.fields import (
    CheckboxField,
    CheckboxGroupField,
    ContentField,
    DateField,
    DateTimeField,
    EmailField,
    FieldGroup,
    FileField,
    FormFieldBase,
    FormStep,
    HiddenField,
    NumberField,
    ObjectListField,
    RadioField,
    SelectField,
    TextareaField,
    TextField,
    TimeField,
    UrlField,
    all_options,
    initial_choices,
    initially_checked,
    input_text,
)
from codeforms.formjs import (
    _KEY,
    COMPARISONS,
    PHONE_PATTERN,
    FormJsIssue,
    value_kind,
)
from codeforms.forms import Form
from codeforms.i18n import get_messages
from codeforms.submission import is_empty, is_multiple, off_step

_SCHEMA_VERSION = 18
_NOTE_PREFIX = "_content_"  # el nombre que pone ``from_formjs`` a los textos fijos


class FormJsExport(BaseModel):
    output: Optional[Dict[str, Any]] = None  # None si hay errores
    errors: List[FormJsIssue]
    warnings: List[FormJsIssue]


def to_formjs(form: Form, locale: Optional[str] = None) -> FormJsExport:
    """Convierte un ``Form`` en un esquema de form-js (un archivo ``.form``)."""
    return _Exporter(locale).run(form)


class _Exporter:
    def __init__(self, locale: Optional[str]):
        self.messages = {**get_messages("en"), **get_messages(locale)}
        self.issues: List[FormJsIssue] = []
        self.ids: Set[str] = set()

    def report(
        self, name: Optional[str], code: str, severity: str = "error", **values: Any
    ) -> None:
        self.issues.append(
            FormJsIssue(
                key=name,
                code=code,
                message=self.messages[code].format(**values),
                severity=severity,
            )
        )

    def lost(self, field: FormFieldBase, *names: str) -> None:
        """Advierte por las propiedades con valor que form-js no tiene."""
        for name in names:
            if getattr(field, name, None) not in (None, False, ""):
                self.report(field.name, "formjs.not_checked", "warning", property=name)

    def run(self, form: Form) -> FormJsExport:
        components = self._content(form.content, form.fields)
        errors = [issue for issue in self.issues if issue.severity == "error"]
        output = {
            "type": "default",
            "id": re.sub(r"[^\w-]", "_", form.name) or "form",
            "schemaVersion": _SCHEMA_VERSION,
            "components": components,
        }
        return FormJsExport(
            output=None if errors else output,
            errors=errors,
            warnings=[issue for issue in self.issues if issue.severity != "error"],
        )

    def _id(self, base: str) -> str:
        base = re.sub(r"\W", "_", base)
        name, count = base, 1
        while name in self.ids:
            count += 1
            name = f"{base}_{count}"
        self.ids.add(name)
        return name

    def _content(
        self, items: List[Any], scope: List[FormFieldBase], prefix: str = ""
    ) -> List[Dict[str, Any]]:
        """``scope`` son los campos que pueden usar las condiciones; ``prefix``, la lista en
        la que están."""
        components = []
        for item in items:
            if isinstance(item, (FormStep, FieldGroup)):
                if isinstance(item, FormStep):
                    self.report(
                        None, "formjs.step_as_group", "warning", title=item.title
                    )
                inner = self._content(
                    item.content if isinstance(item, FormStep) else item.fields, scope
                )
                if item.description:
                    inner.insert(0, self._text("Text", item.description))
                group = {"type": "group", "id": self._id("Group"), "label": item.title}
                components.append({**group, "components": inner})
                self._check_text(item.title, None)
                continue
            component = self._field(item, prefix)
            if component is None:
                continue
            condition = self._condition(item, scope, bool(prefix))
            if condition:
                component["conditional"] = {"hide": f"={condition}"}
            components.append(component)
        return components

    def _condition(
        self, field: FormFieldBase, scope: List[FormFieldBase], in_list: bool
    ) -> str:
        if not field.visible_when:
            return ""
        by_name = {item.name: item for item in scope}
        for name in _sources(field.visible_when):
            if name not in by_name:
                self.report(field.name, "formjs.condition_unknown", key=name)
                return ""
        kinds = {name: value_kind(item) for name, item in by_name.items()}
        expression = hidden_unless(
            field.visible_when, kinds, "this." if in_list else ""
        )
        if expression is None:
            self.report(field.name, "formjs.condition_not_exported")
        return expression or ""

    def _check_text(self, text: Optional[str], name: Optional[str]) -> None:
        """form-js evalúa como expresión un texto con "=" al principio o con llaves."""
        if text and (text.startswith("=") or ("{{" in text and "}}" in text)):
            self.report(name, "formjs.read_as_expression", text=text[:30])

    def _text(self, name: str, text: str) -> Dict[str, Any]:
        self._check_text(text, None)
        if name.startswith(_NOTE_PREFIX):
            name = name[len(_NOTE_PREFIX) :]
        if text.strip() == "---":
            return {"type": "separator", "id": self._id(name)}
        return {"type": "text", "id": self._id(name), "text": text}

    # --- Campos ---

    def _field(self, field: FormFieldBase, prefix: str) -> Optional[Dict[str, Any]]:
        if isinstance(field, ContentField):
            return self._text(field.name, field.content)
        if isinstance(field, HiddenField):
            self.report(field.name, "formjs.hidden_field", "warning")
            return None
        builder = next(
            (build for kind, build in _BUILDERS.items() if type(field) is kind), None
        )
        if builder is None:
            kind = field.field_type_value
            self.report(field.name, "formjs.unsupported_component", type=kind)
            return None
        if not _KEY.fullmatch(field.name):
            self.report(field.name, "formjs.key_invalid", key=field.name)
            return None

        self._check_text(field.label, field.name)
        self._check_text(field.help_text, field.name)
        component: Dict[str, Any] = {
            "type": "",
            "id": self._id(f"Field_{prefix}{field.name}"),
            "key": field.name,
            "label": field.label or "",
        }
        if field.help_text:
            component["description"] = field.help_text
        if field.readonly:
            component["readonly"] = True
        if field.required:
            component["validate"] = {"required": True}
        properties: Dict[str, Any] = dict(field.attributes)
        if field.placeholder:
            properties["placeholder"] = field.placeholder
        if field.compare_with:
            symbols = {operator: symbol for symbol, operator in COMPARISONS.items()}
            properties["compare_with"] = ", ".join(
                f"{symbols[rule.operator]} {rule.field}" for rule in field.compare_with
            )
            messages = {rule.message for rule in field.compare_with}
            if len(messages) > 1:  # la propiedad es una sola para todas
                self.report(
                    field.name, "formjs.not_checked", "warning", property="message"
                )
            elif messages != {None}:
                properties["compare_message"] = messages.pop()
        if properties:
            component["properties"] = properties
        self.lost(field, "dependent_options")
        builder(self, field, component)
        return component

    def _rules(self, field: FormFieldBase, component: Dict[str, Any]) -> None:
        """Pasa a ``validate`` las reglas que form-js tiene para ese componente."""
        kind = component["type"]
        names = {}
        if kind in ("textfield", "textarea"):
            names = {"minlength": "minLength", "maxlength": "maxLength"}
        elif kind == "number":
            names = {"min": "min", "max": "max"}
        validate = component.get("validate", {})
        for rule in field.validation_rules:
            if rule.type == "regex" and kind == "textfield":
                if rule.value == PHONE_PATTERN and "validationType" not in validate:
                    validate["validationType"] = "phone"
                    continue
                if "pattern" not in validate:
                    validate["pattern"] = str(rule.value)
                    validate["patternErrorMessage"] = rule.message
                    continue
            elif rule.type in names and names[rule.type] not in validate:
                validate[names[rule.type]] = rule.value
                continue
            if rule.type != "required":
                self.report(
                    field.name, "formjs.not_checked", "warning", property=rule.type
                )
        pattern = validate.get("pattern")
        if pattern:
            validate.setdefault("validationType", "custom")
            if pattern.startswith("="):  # sería una expresión
                validate["pattern"] = f"(?:{pattern})"
        if validate:
            component["validate"] = validate

    def _string(self, field: Any, component: Dict[str, Any]) -> None:
        is_area = isinstance(field, TextareaField)
        component["type"] = "textarea" if is_area else "textfield"
        validate = component.setdefault("validate", {})
        if isinstance(field, EmailField):
            validate["validationType"] = "email"
        for name, key in (("minlength", "minLength"), ("maxlength", "maxLength")):
            if getattr(field, name, None) is not None:
                validate[key] = getattr(field, name)
        pattern = getattr(field, "pattern", None)
        if pattern:
            # Se controla desde el principio del texto; en form-js, en cualquier parte
            if not pattern.startswith("^") or "|" in pattern:
                pattern = f"^(?:{pattern})"
            validate["pattern"] = pattern
        if isinstance(field, UrlField):
            component.setdefault("properties", {})["type"] = "url"
        if is_area and field.rows:
            component.setdefault("properties", {})["rows"] = field.rows
        if not is_empty(field.default_value):
            component["defaultValue"] = str(field.default_value)
            self._check_text(component["defaultValue"], field.name)
        self._rules(field, component)
        if not component["validate"]:
            del component["validate"]

    def _number(self, field: NumberField, component: Dict[str, Any]) -> None:
        component["type"] = "number"
        validate = component.setdefault("validate", {})
        for name, key in (("min_value", "min"), ("max_value", "max")):
            if getattr(field, name) is not None:
                validate[key] = _number(getattr(field, name))
        if field.step and field.step > 0:
            if off_step(field, 0):  # form-js cuenta desde cero, no desde el mínimo
                self.lost(field, "step")
            else:
                step = Fraction(str(field.step))
                digits = max(
                    0, -Decimal(str(field.step)).normalize().as_tuple().exponent
                )
                component["decimalDigits"] = digits
                if step != Fraction(1, 10**digits):
                    component["increment"] = _number(field.step)
        if not is_empty(field.default_value):
            component["defaultValue"] = _number(field.default_value)
        self._rules(field, component)
        if not component["validate"]:
            del component["validate"]

    def _datetime(self, field: Any, component: Dict[str, Any]) -> None:
        label = component.pop("label")
        component["type"] = "datetime"
        component["subtype"] = "date"
        if isinstance(field, TimeField):
            component["subtype"] = "time"
        elif isinstance(field, DateTimeField):
            component["subtype"] = "datetime"
        if not isinstance(field, TimeField):
            component["dateLabel"] = label
        if not isinstance(field, DateField):
            component["timeLabel"] = label if isinstance(field, TimeField) else ""
            component["timeSerializingFormat"] = "no_timezone"
            component["timeInterval"] = 15
            component["use24h"] = True
        if not is_empty(field.default_value):
            component["defaultValue"] = input_text(field.default_value)
        self.lost(field, "min_date", "max_date")
        self._rules(field, component)

    def _checkbox(self, field: CheckboxField, component: Dict[str, Any]) -> None:
        component["type"] = "checkbox"
        if initially_checked(field):
            component["defaultValue"] = True
        self._rules(field, component)

    def _options(self, field: Any, component: Dict[str, Any]) -> None:
        if isinstance(field, SelectField):
            component["type"] = "taglist" if field.multiple else "select"
        else:
            component["type"] = (
                "radio" if isinstance(field, RadioField) else "checklist"
            )
        options = all_options(field)
        component["values"] = [{"label": o.label, "value": o.value} for o in options]
        if not options:
            self.report(field.name, "formjs.no_options")
        chosen = initial_choices(field)
        default = [option.value for option in options if option.value in chosen]
        if default:
            component["defaultValue"] = default if is_multiple(field) else default[0]
        self.lost(field, "min_selected", "max_selected")
        self._rules(field, component)

    def _file(self, field: FileField, component: Dict[str, Any]) -> None:
        component["type"] = "filepicker"
        if component.pop("description", None):
            self.lost(field, "help_text")
        self.lost(field, "max_size", "max_files")
        if field.accept:
            component["accept"] = field.accept
        if field.multiple:
            component["multiple"] = True
        self._rules(field, component)

    def _list(self, field: ObjectListField, component: Dict[str, Any]) -> None:
        for name in ("key", "description", "readonly", "validate"):
            component.pop(name, None)
        self.lost(field, "help_text", "readonly", "required", "min_items", "max_items")
        component["type"] = "dynamiclist"
        component["path"] = field.name
        component["isRepeating"] = True
        component["allowAddRemove"] = True
        rows = field.default_value if isinstance(field.default_value, list) else []
        if any(rows):
            self.report(field.name, "formjs.list_default", "warning")
        component["defaultRepetitions"] = len(rows) or field.min_items or 0
        component["components"] = self._content(
            field.fields, field.fields, f"{field.name}_"
        )
        self._rules(field, component)


_BUILDERS = {
    TextField: _Exporter._string,
    EmailField: _Exporter._string,
    UrlField: _Exporter._string,
    TextareaField: _Exporter._string,
    NumberField: _Exporter._number,
    DateField: _Exporter._datetime,
    DateTimeField: _Exporter._datetime,
    TimeField: _Exporter._datetime,
    CheckboxField: _Exporter._checkbox,
    CheckboxGroupField: _Exporter._options,
    RadioField: _Exporter._options,
    SelectField: _Exporter._options,
    FileField: _Exporter._file,
    ObjectListField: _Exporter._list,
}


def _sources(rules: List[Any]) -> List[str]:
    names: List[str] = []
    for rule in rules:
        names += _sources(rule.any_of) if rule.any_of else [rule.field]
    return names


def _number(value: Any) -> Any:
    """Sin decimales de más: 5 en vez de 5.0."""
    return int(value) if isinstance(value, float) and value.is_integer() else value

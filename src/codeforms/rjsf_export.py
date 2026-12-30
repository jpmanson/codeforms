"""Exporta un formulario a react-jsonschema-form (rjsf), para dibujarlo en React.

    result = to_rjsf(form)
    result.json_schema, result.ui_schema  # las propiedades ``schema`` y ``uiSchema``

El esquema no es el de ``form_to_json_schema``: rjsf también lo usa para dibujar. Los campos
condicionales van dentro de ``then``, porque ``uiSchema`` no puede ocultarlos, y no usa
``const`` ni ``oneOf``, porque rjsf los completa sin que la persona elija.
"""

import re
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel

from codeforms.export import _field_to_json_schema_property
from codeforms.fields import (
    CheckboxField,
    CheckboxGroupField,
    ContentField,
    DateField,
    DateTimeField,
    FieldGroup,
    FileField,
    FormFieldBase,
    FormStep,
    HiddenField,
    NumberField,
    ObjectListField,
    RadioField,
    SelectOption,
    TextareaField,
    TimeField,
    UrlField,
    VisibilityRule,
    all_options,
    initial_choices,
    initially_checked,
    input_text,
)
from codeforms.forms import Form, _rule_holds
from codeforms.i18n import get_messages
from codeforms.schema_conditions import _condition
from codeforms.submission import is_multiple, off_step

Schema = Dict[str, Any]

# Lo que Python acepta en una expresión regular y JavaScript no
_PYTHON_ONLY = re.compile(r"\(\?(?![:=!]|<[=!])|\\[AZaNU]|(?<!\\)[*+?}]\+")
_ESCAPE = re.compile(r"\\(.)", re.S)


class RjsfIssue(BaseModel):
    key: Optional[str] = None  # nombre del campo: "items.precio" dentro de una lista
    code: str
    message: str


class RjsfExport(BaseModel):
    json_schema: Dict[str, Any]
    ui_schema: Dict[str, Any]
    warnings: List[RjsfIssue]  # lo que rjsf no muestra o no controla


def to_rjsf(form: Form, locale: Optional[str] = None) -> RjsfExport:
    """Convierte un ``Form`` en el ``schema`` y el ``uiSchema`` de react-jsonschema-form."""
    return _Exporter(form.strict, locale).run(form)


class _Exporter:
    def __init__(self, strict: bool, locale: Optional[str]):
        self.strict = strict
        self.messages = {**get_messages("en"), **get_messages(locale)}
        self.warnings: List[RjsfIssue] = []

    def warn(self, key: Optional[str], code: str, **values: Any) -> None:
        message = self.messages[code].format(**values)
        self.warnings.append(RjsfIssue(key=key, code=code, message=message))

    def run(self, form: Form) -> RjsfExport:
        self._flattened(form.content)
        schema, ui_schema = self._object(form.fields)
        ui_schema["ui:submitButtonOptions"] = {
            "submitText": self.messages["export.submit"]
        }
        return RjsfExport(
            json_schema={
                "$schema": "http://json-schema.org/draft-07/schema#",
                "title": form.name,
                **schema,
            },
            ui_schema=ui_schema,
            warnings=self.warnings,
        )

    def _flattened(self, items: List[Any]) -> None:
        """Agrupar los campos en rjsf cambiaría la forma de los datos."""
        for item in items:
            if isinstance(item, (FormStep, FieldGroup)):
                self.warn(None, "rjsf.group", title=item.title)
            if isinstance(item, FormStep):
                self._flattened(item.content)

    def _object(
        self, fields: List[FormFieldBase], prefix: str = ""
    ) -> Tuple[Schema, Schema]:
        """El esquema y el uiSchema de un objeto con esos campos."""
        by_name = {field.name: field for field in fields}
        properties: Schema = {}
        required: List[str] = []
        blocks: List[Schema] = []
        ui_schema: Schema = {}
        order: List[str] = []

        for field in fields:
            path = prefix + field.name
            if isinstance(field, ContentField):
                self.warn(path, "rjsf.content")
                continue
            order.append(field.name)
            tests = self._visible(field, by_name)
            if tests is None:
                self.warn(path, "rjsf.condition")
            prop, ui = self._field(field, path)
            # Si no se sabe cuándo está visible, no se puede exigir
            is_required = (
                field.required
                and tests is not None
                and not (self.strict and field.readonly)
            )
            if ui:
                ui_schema[field.name] = ui
            for extra, options in self._variants(field, by_name, path):
                found = [*(tests or []), *extra]
                variant = prop
                if options is not None:
                    variant = self._with_options(field, prop, options)
                if not found:
                    properties[field.name] = variant
                    if is_required:
                        required.append(field.name)
                    continue
                then = _block(blocks, _all(found))
                then["properties"][field.name] = variant
                if is_required:
                    then.setdefault("required", []).append(field.name)

        schema: Schema = {"type": "object", "properties": properties}
        if required:
            schema["required"] = required
        if blocks:
            schema["allOf"] = blocks
            # rjsf pone al final los campos condicionales
            ui_schema["ui:order"] = order
        else:  # rechazaría los campos que agrega ``then``
            schema["additionalProperties"] = False
        return schema, ui_schema

    # --- Condiciones ---

    def _visible(
        self,
        field: FormFieldBase,
        by_name: Dict[str, FormFieldBase],
        parents: Tuple[str, ...] = (),
    ) -> Optional[List[Schema]]:
        """Lo que cumplen los datos cuando el campo está visible: vacío si es siempre, None si
        no se puede expresar."""
        tests = []
        for rule in field.visible_when or []:
            test = self._test(rule, by_name, (*parents, field.name))
            if test is None:
                return None
            tests.append(test)
        return tests

    def _test(
        self,
        rule: VisibilityRule,
        by_name: Dict[str, FormFieldBase],
        parents: Tuple[str, ...],
    ) -> Optional[Schema]:
        if rule.any_of:
            tests = [self._test(item, by_name, parents) for item in rule.any_of]
            return None if None in tests else {"anyOf": tests}
        test = _condition(rule, by_name, self.strict)
        source = by_name.get(rule.field)
        if test is None or not self.strict or not source or source.name in parents:
            return test
        # rjsf conserva el valor de un campo oculto, y para el servidor está vacío
        shown = [
            *(self._visible(source, by_name, parents) or []),
            *self._has_options(source, by_name, parents),
        ]
        if not shown:
            return test
        if _rule_holds(rule, {}):
            return {"anyOf": [{"not": _all(shown)}, test]}
        return {"allOf": [*shown, test]}

    def _variants(
        self, field: FormFieldBase, by_name: Dict[str, FormFieldBase], path: str
    ) -> List[Tuple[List[Schema], Optional[List[SelectOption]]]]:
        """Las opciones del campo para cada valor del que depende (``dependent_options``)."""
        if not hasattr(field, "options"):
            return [([], None)]
        config = field.dependent_options
        if not config:
            # Sin opciones no hay nada que elegir, y ``enum`` no puede ser vacío
            has_options = any(option.value for option in field.options)
            return [([], field.options)] if has_options else []
        parent = by_name.get(config.depends_on)
        if parent is not None and is_multiple(parent):
            self.warn(path, "rjsf.dependent_options", field=parent.name)
            return [(self._has_options(field, by_name, ()), all_options(field))]
        return [
            ([self._test(rule, by_name, (field.name,))], config.options_map[key])
            for key, rule in _option_rules(field, parent)
        ]

    def _has_options(
        self,
        field: FormFieldBase,
        by_name: Dict[str, FormFieldBase],
        parents: Tuple[str, ...],
    ) -> List[Schema]:
        """Un campo sin opciones para lo elegido en el otro no se muestra."""
        config = field.dependent_options
        if not config or not hasattr(field, "options"):
            return []
        rules = _option_rules(field, by_name.get(config.depends_on))
        parents = (*parents, field.name)
        tests = [self._test(rule, by_name, parents) for _, rule in rules]
        return [{"anyOf": tests} if tests else {"not": {}}]

    # --- Campos ---

    def _field(self, field: FormFieldBase, path: str) -> Tuple[Schema, Schema]:
        prop = _field_to_json_schema_property(field, self.strict)
        ui: Schema = {}
        options: Schema = {}
        if field.placeholder:
            ui["ui:placeholder"] = field.placeholder

        default = prop.pop("default", None)
        if isinstance(field, CheckboxField):
            if prop.pop("const", None) or (self.strict and field.required):
                prop["enum"] = [True]  # con ``const``, rjsf la marca sola
            default = True if initially_checked(field) else None
        elif isinstance(field, HiddenField):
            ui["ui:widget"] = "hidden"
            default = field.value if default is None else default
        elif isinstance(field, FileField):
            file = prop["items"] if field.multiple else prop
            # Cuenta el texto completo, con el nombre del archivo
            for name in ("maxLength", "contentEncoding", "contentMediaType"):
                file.pop(name, None)
            file["format"] = "data-url"
            default = None
            if field.accept:
                options["accept"] = field.accept
        elif isinstance(field, (DateTimeField, TimeField)):
            # Con ``format``, rjsf pasa la hora a UTC
            del prop["format"]
            is_time = isinstance(field, TimeField)
            options["inputType"] = "time" if is_time else "datetime-local"
        elif isinstance(field, UrlField):
            del prop["format"]  # no admite letras con acento
            prop.setdefault("pattern", "^https?://")
            ui["ui:widget"] = "uri"
        elif isinstance(field, TextareaField):
            ui["ui:widget"] = "textarea"
            if field.rows:
                options["rows"] = field.rows
        elif hasattr(field, "options"):
            default = None  # lo pone ``_with_options``
            self._choices(field, ui, options)
        elif isinstance(field, ObjectListField):
            prop["items"], items_ui = self._object(field.fields, f"{path}.")
            if items_ui:
                ui["items"] = items_ui

        if default is not None:
            is_text = prop["type"] == "string"
            prop["default"] = input_text(default) if is_text else default
        self._limits(field, prop, path)
        if options:
            ui["ui:options"] = options
        return prop, ui

    def _choices(self, field: FormFieldBase, ui: Schema, options: Schema) -> None:
        if isinstance(field, RadioField):
            ui["ui:widget"] = "radio"
        elif isinstance(field, CheckboxGroupField):
            ui["ui:widget"] = "checkboxes"
        if getattr(field, "inline", False):
            options["inline"] = True
        choices = all_options(field)
        labels = {option.value: option.label for option in choices if option.value}
        if not is_multiple(field) and not isinstance(field, RadioField):
            blank = [option.label for option in choices if not option.value]
            if blank and blank[0]:
                ui.setdefault("ui:placeholder", blank[0])
        # Por posición lo entienden rjsf 5 y 6; por valor, que hace falta si las opciones
        # cambian, solo la 6
        ui["ui:enumNames"] = (
            labels if field.dependent_options else list(labels.values())
        )

    def _with_options(
        self, field: FormFieldBase, prop: Schema, options: List[SelectOption]
    ) -> Schema:
        # Una opción vacía es la de "Elegir…": rjsf ya tiene la suya
        values = list(dict.fromkeys(o.value for o in options if o.value))
        chosen = initial_choices(field)
        if field.default_value is None:
            chosen = {option.value for option in options if option.selected}
        default = [value for value in values if value in chosen]
        result = dict(prop)
        if is_multiple(field):
            result["items"] = {**prop["items"], "enum": values}
        else:
            result["enum"] = values
        if default:
            result["default"] = default if is_multiple(field) else default[0]
        return result

    def _limits(self, field: FormFieldBase, prop: Schema, path: str) -> None:
        """Ajusta lo que ajv, el validador de rjsf, controlaría distinto, y avisa."""
        lost = []
        if isinstance(field, DateField):
            lost += [n for n in ("min_date", "max_date") if getattr(field, n)]
        if isinstance(field, FileField):
            lost += [n for n in ("accept", "max_size") if getattr(field, n)]
        if isinstance(field, NumberField) and off_step(field, 0):
            lost.append("step")
        if prop["type"] == "array":
            if not field.required:
                # Uno opcional puede quedar vacío, y rjsf agregaría filas sin completar
                if prop.pop("minItems", 0):
                    is_choice = hasattr(field, "options")
                    lost.append("min_selected" if is_choice else "min_items")
            elif isinstance(field, FileField):
                prop["contains"] = {}  # con ``minItems``, rjsf agrega un archivo vacío
            elif self.strict:
                prop["minItems"] = max(prop.get("minItems", 0), 1)
        if "pattern" in prop:
            pattern = js_pattern(prop["pattern"])
            if pattern is None:
                del prop["pattern"]
                lost.append("pattern")
            else:
                prop["pattern"] = pattern
        for name in lost:
            self.warn(path, "rjsf.not_checked", property=name)


def _option_rules(
    field: FormFieldBase, parent: Optional[FormFieldBase]
) -> List[Tuple[str, VisibilityRule]]:
    """Cuándo vale cada clave de ``options_map`` que tiene opciones."""
    rules = []
    for key, options in field.dependent_options.options_map.items():
        value = None if parent is None else _parent_value(parent, key)
        if value is not None and any(option.value for option in options):
            operator = "contains" if is_multiple(parent) else "equals"
            rule = VisibilityRule(field=parent.name, operator=operator, value=value)
            rules.append((key, rule))
    return rules


def _parent_value(parent: FormFieldBase, key: str) -> Any:
    """El dato que corresponde a una clave de ``options_map``; None si no hay ninguno."""
    if isinstance(parent, CheckboxField):
        return {"true": True, "false": False}.get(key)
    if isinstance(parent, NumberField):
        try:
            number = float(key)
        except ValueError:
            return None
        return int(number) if number.is_integer() else number
    return key


def js_pattern(pattern: str) -> Optional[str]:
    """La expresión regular como la acepta JavaScript con ``u``; None si no se puede."""
    pattern = str(pattern)
    if _PYTHON_ONLY.search(pattern):
        return None

    def clean(match: "re.Match[str]") -> str:
        char = match.group(1)
        # ``\-`` solo vale dentro de corchetes; ``\x2d`` vale siempre
        if char == "-":
            return r"\x2d"
        if char.isalnum() or char in r"^$\.*+?()[]{}|/":
            return match.group(0)
        return char

    return _ESCAPE.sub(clean, pattern)


def _all(tests: List[Schema]) -> Schema:
    return tests[0] if len(tests) == 1 else {"allOf": tests}


def _block(blocks: List[Schema], test: Schema) -> Schema:
    """El ``then`` para esa condición: los campos con la misma van juntos."""
    for block in blocks:
        if block["if"] == test:
            return block["then"]
    blocks.append({"if": test, "then": {"properties": {}}})
    return blocks[-1]["then"]

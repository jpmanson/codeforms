"""Importación de formularios de form-js (Camunda Modeler)."""

import json

import pytest

from codeforms import (
    CheckboxField,
    CheckboxGroupField,
    ContentField,
    DateField,
    DateTimeField,
    EmailField,
    FieldGroup,
    FileField,
    Form,
    NumberField,
    ObjectListField,
    RadioField,
    SelectField,
    TextareaField,
    TextField,
    TimeField,
    UrlField,
    from_formjs,
)

OPTIONS = [{"label": "Uno", "value": "1"}, {"label": "Dos", "value": 2}]


def convert(*components, **kwargs):
    return from_formjs({"id": "Form_x", "type": "default", "components": list(components)}, **kwargs)


def field(component):
    result = convert(component)
    assert not result.errors, result.errors
    return result.form.content[0]


def codes(result):
    return [issue.code for issue in result.errors]


@pytest.mark.parametrize(
    "component, expected",
    [
        ({"type": "textfield"}, TextField),
        ({"type": "textfield", "validate": {"validationType": "email"}}, EmailField),
        ({"type": "textfield", "properties": {"type": "url"}}, UrlField),
        ({"type": "textarea"}, TextareaField),
        ({"type": "number"}, NumberField),
        ({"type": "datetime"}, DateField),
        ({"type": "datetime", "subtype": "datetime"}, DateTimeField),
        ({"type": "datetime", "subtype": "time"}, TimeField),
        ({"type": "checkbox"}, CheckboxField),
        ({"type": "select", "values": OPTIONS}, SelectField),
        ({"type": "taglist", "values": OPTIONS}, SelectField),
        ({"type": "radio", "values": OPTIONS}, RadioField),
        ({"type": "checklist", "values": OPTIONS}, CheckboxGroupField),
        ({"type": "filepicker", "accept": ".pdf"}, FileField),
    ],
)
def test_each_component_has_a_field(component, expected):
    result = field({"key": "campo", "label": "Campo", **component})
    assert type(result) is expected
    assert (result.name, result.label) == ("campo", "Campo")


def test_validation_and_defaults_are_kept():
    text = field({"type": "textfield", "key": "a", "description": "Ayuda", "defaultValue": "x",
                  "validate": {"required": True, "minLength": 2, "maxLength": 5, "pattern": "^x"}})
    assert (text.required, text.minlength, text.maxlength) == (True, 2, 5)
    assert (text.help_text, text.default_value) == ("Ayuda", "x")
    assert text.validation_rules[0].value == "^x"

    number = field({"type": "number", "key": "n", "decimalDigits": 2, "defaultValue": 0,
                    "validate": {"min": 0, "max": 10}})
    assert (number.min_value, number.max_value, number.step, number.default_value) == (0, 10, 0.01, 0)

    select = field({"type": "select", "key": "s", "values": OPTIONS, "defaultValue": 2})
    assert [(o.value, o.selected) for o in select.options] == [("1", False), ("2", True)]


def test_custom_properties_complete_what_form_js_lacks():
    area = field({"type": "textarea", "key": "a",
                  "properties": {"placeholder": "Escribir", "rows": "6", "data_flags": 1}})
    assert (area.placeholder, area.rows, area.attributes) == ("Escribir", 6, {"data_flags": "1"})


def test_groups_and_static_text():
    form = convert(
        {"type": "text", "id": "T1", "text": "Hola"},
        {"type": "group", "id": "G1", "label": "Datos", "components": [
            {"type": "textfield", "key": "a"},
            {"type": "group", "id": "G2", "label": "Detalle", "components": [
                {"type": "textfield", "key": "b"}]}]},
        {"type": "button", "action": "submit"},
    ).form
    assert isinstance(form.content[0], ContentField)
    group = form.content[1]
    assert isinstance(group, FieldGroup) and group.title == "Datos"
    assert [f.name for f in group.fields] == ["a", "_content_G2", "b"]
    assert len(form.content) == 2


def test_dynamic_list():
    items = field({"type": "dynamiclist", "path": "items", "label": "Ítems", "defaultRepetitions": 2,
                   "components": [{"type": "textfield", "key": "producto", "validate": {"required": True}},
                                  {"type": "number", "key": "cantidad"}]})
    assert isinstance(items, ObjectListField)
    assert [f.name for f in items.fields] == ["producto", "cantidad"]
    assert items.default_value == [{}, {}]


def test_result_is_deterministic_and_survives_json():
    component = {"type": "textfield", "key": "a", "conditional": {"hide": '=b = "x"'}}
    first, second = (convert(component, {"type": "textfield", "key": "b"}).form for _ in range(2))
    assert first.model_dump_json() == second.model_dump_json()
    assert Form.loads(json.loads(first.model_dump_json())) == first


@pytest.mark.parametrize(
    "component, code",
    [
        ({"type": "html", "content": "<b>"}, "formjs.unsupported_component"),
        ({"type": "table", "key": "t"}, "formjs.unsupported_component"),
        ({"type": "textfield"}, "formjs.key_missing"),
        ({"type": "textfield", "key": "a.b"}, "formjs.key_invalid"),
        ({"type": "textfield", "key": "a", "label": "=b"}, "formjs.expression"),
        ({"type": "text", "text": "Hola {{nombre}}"}, "formjs.expression"),
        ({"type": "number", "key": "a", "validate": {"min": "=b"}}, "formjs.expression"),
        ({"type": "textfield", "key": "a", "readonly": "=b"}, "formjs.expression"),
        ({"type": "select", "key": "a"}, "formjs.no_options"),
        ({"type": "select", "key": "a", "valuesKey": "b"}, "formjs.unsupported_property"),
        ({"type": "textfield", "key": "a", "validate": {"pattern": "("}}, "formjs.invalid_value"),
        ({"type": "number", "key": "a", "validate": {"min": "x"}}, "formjs.invalid_value"),
        ({"type": "textfield", "key": "a", "conditional": {"hide": "=f(b)"}}, "formjs.condition_invalid"),
        ({"type": "textfield", "key": "a", "conditional": {"hide": "=b"}}, "formjs.condition_unknown"),
        ({"type": "dynamiclist", "path": "a", "components": [
            {"type": "filepicker", "key": "b"}]}, "formjs.unsupported_component"),
    ],
)
def test_what_has_no_equivalent_is_reported(component, code):
    result = convert(component)
    assert result.form is None
    assert code in codes(result)


def test_repeated_keys_and_readonly_sources():
    assert codes(convert({"type": "number", "key": "a"}, {"type": "number", "key": "a"})) == [
        "formjs.key_repeated"]
    assert codes(convert({"type": "number", "key": "a", "readonly": True},
                         {"type": "number", "key": "b", "conditional": {"hide": "=a > 1"}})) == [
        "formjs.condition_readonly"]


@pytest.mark.parametrize("schema", ["no es json", "[]", "{}", {"components": "x"}, {"components": [1]}])
def test_not_a_form(schema):
    result = from_formjs(schema, locale="es")
    assert codes(result) == ["formjs.not_a_form"]
    assert "form-js" in result.errors[0].message


def test_condition_on_options_compares_text():
    form = convert({"type": "select", "key": "nivel", "values": OPTIONS},
                   {"type": "textfield", "key": "a", "conditional": {"hide": "=nivel = 2"}}).form
    assert form.fields[1].visible_when[0].value == "2"

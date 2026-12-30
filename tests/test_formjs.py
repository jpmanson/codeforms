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
    to_formjs,
)

OPTIONS = [{"label": "Uno", "value": "1"}, {"label": "Dos", "value": 2}]


def convert(*components, **kwargs):
    return from_formjs(
        {"id": "Form_x", "type": "default", "components": list(components)}, **kwargs
    )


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
    text = field(
        {
            "type": "textfield",
            "key": "a",
            "description": "Ayuda",
            "defaultValue": "x",
            "validate": {
                "required": True,
                "minLength": 2,
                "maxLength": 5,
                "pattern": "^x",
            },
        }
    )
    assert (text.required, text.minlength, text.maxlength) == (True, 2, 5)
    assert (text.help_text, text.default_value) == ("Ayuda", "x")
    assert text.validation_rules[0].value == "^x"

    number = field(
        {
            "type": "number",
            "key": "n",
            "decimalDigits": 2,
            "defaultValue": 0,
            "validate": {"min": 0, "max": 10},
        }
    )
    assert (number.min_value, number.max_value, number.step, number.default_value) == (
        0,
        10,
        0.01,
        0,
    )

    select = field({"type": "select", "key": "s", "values": OPTIONS, "defaultValue": 2})
    assert [(o.value, o.selected) for o in select.options] == [
        ("1", False),
        ("2", True),
    ]


def test_custom_properties_complete_what_form_js_lacks():
    area = field(
        {
            "type": "textarea",
            "key": "a",
            "properties": {"placeholder": "Escribir", "rows": "6", "data_flags": 1},
        }
    )
    assert (area.placeholder, area.rows, area.attributes) == (
        "Escribir",
        6,
        {"data_flags": "1"},
    )


def test_groups_and_static_text():
    form = convert(
        {"type": "text", "id": "T1", "text": "Hola"},
        {
            "type": "group",
            "id": "G1",
            "label": "Datos",
            "components": [
                {"type": "textfield", "key": "a"},
                {
                    "type": "group",
                    "id": "G2",
                    "label": "Detalle",
                    "components": [{"type": "textfield", "key": "b"}],
                },
            ],
        },
        {"type": "button", "action": "submit"},
    ).form
    assert isinstance(form.content[0], ContentField)
    group = form.content[1]
    assert isinstance(group, FieldGroup) and group.title == "Datos"
    assert [f.name for f in group.fields] == ["a", "_content_G2", "b"]
    assert len(form.content) == 2


def test_dynamic_list():
    items = field(
        {
            "type": "dynamiclist",
            "path": "items",
            "label": "Ítems",
            "defaultRepetitions": 2,
            "components": [
                {
                    "type": "textfield",
                    "key": "producto",
                    "validate": {"required": True},
                },
                {"type": "number", "key": "cantidad"},
            ],
        }
    )
    assert isinstance(items, ObjectListField)
    assert [f.name for f in items.fields] == ["producto", "cantidad"]
    assert items.default_value == [{}, {}]


def test_result_is_deterministic_and_survives_json():
    component = {"type": "textfield", "key": "a", "conditional": {"hide": '=b = "x"'}}
    first, second = (
        convert(component, {"type": "textfield", "key": "b"}).form for _ in range(2)
    )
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
        (
            {"type": "number", "key": "a", "validate": {"min": "=b"}},
            "formjs.expression",
        ),
        ({"type": "textfield", "key": "a", "readonly": "=b"}, "formjs.expression"),
        ({"type": "select", "key": "a"}, "formjs.no_options"),
        (
            {"type": "select", "key": "a", "valuesKey": "b"},
            "formjs.unsupported_property",
        ),
        (
            {"type": "textfield", "key": "a", "validate": {"pattern": "("}},
            "formjs.invalid_value",
        ),
        (
            {"type": "number", "key": "a", "validate": {"min": "x"}},
            "formjs.invalid_value",
        ),
        (
            {"type": "textfield", "key": "a", "conditional": {"hide": "=f(b)"}},
            "formjs.condition_invalid",
        ),
        (
            {"type": "textfield", "key": "a", "conditional": {"hide": "=b"}},
            "formjs.condition_unknown",
        ),
        (
            {
                "type": "dynamiclist",
                "path": "a",
                "components": [{"type": "filepicker", "key": "b"}],
            },
            "formjs.unsupported_component",
        ),
    ],
)
def test_what_has_no_equivalent_is_reported(component, code):
    result = convert(component)
    assert result.form is None
    assert code in codes(result)


def test_repeated_keys_and_readonly_sources():
    assert codes(
        convert({"type": "number", "key": "a"}, {"type": "number", "key": "a"})
    ) == ["formjs.key_repeated"]
    assert codes(
        convert(
            {"type": "number", "key": "a", "readonly": True},
            {"type": "number", "key": "b", "conditional": {"hide": "=a > 1"}},
        )
    ) == ["formjs.condition_readonly"]


@pytest.mark.parametrize(
    "schema", ["no es json", "[]", "{}", {"components": "x"}, {"components": [1]}]
)
def test_not_a_form(schema):
    result = from_formjs(schema, locale="es")
    assert codes(result) == ["formjs.not_a_form"]
    assert "form-js" in result.errors[0].message


def test_condition_on_options_compares_text():
    form = convert(
        {"type": "select", "key": "nivel", "values": OPTIONS},
        {"type": "textfield", "key": "a", "conditional": {"hide": "=nivel = 2"}},
    ).form
    assert form.fields[1].visible_when[0].value == "2"


# --- Condiciones que cambian según la versión de form-js ---

SOURCES = [
    {"type": "number", "key": "n"},
    {"type": "textfield", "key": "t"},
    {"type": "checkbox", "key": "k"},
    {"type": "datetime", "key": "d", "subtype": "date"},
    {"type": "taglist", "key": "m", "values": [{"label": "A", "value": "a"}]},
    {"type": "select", "key": "s", "values": [{"label": "1", "value": "1"}]},
    {"type": "checkbox", "key": "oculta", "conditional": {"hide": '=t = "x"'}},
]


def null_warnings(expression):
    target = {"type": "textfield", "key": "z", "conditional": {"hide": expression}}
    result = from_formjs({"components": [*SOURCES, target]})
    assert not result.errors, result.errors
    assert all(issue.code == "formjs.condition_null" for issue in result.warnings)
    return [(issue.key, issue.message.split("'")[1]) for issue in result.warnings]


# Se compararon con form-js 1.8, 1.15 y 2.3
@pytest.mark.parametrize(
    "expression, source",
    [
        ("=n < 5", "n"),
        ("=n >= 5 and k", "n"),
        ('=n = ""', "n"),
        ("=t = 5", "t"),
        ("=oculta", "oculta"),
        ('=d < "2026-01-01"', "d"),
        ('=d = null or d < "2026-01-01"', "d"),
        ('=date(d) < date("2026-01-01")', "d"),
        ("=t = null or n < 5", "n"),
    ],
)
def test_condition_that_depends_on_the_version(expression, source):
    assert null_warnings(expression) == [("z", source)]


@pytest.mark.parametrize(
    "expression",
    [
        "=n = 5",
        "=n = null or n < 5",
        "=n != null and n < 5",
        "=not(n < 5)",
        '=t = "a" or k',
        '=list contains(m, "a")',
        "=count(m) = 0",
        "=s = 1",
        '=d = "2026-01-01"',
        '=d in ("2026-01-01", "2026-02-01")',
        '=d = null or date(d) < date("2026-01-01")',
    ],
)
def test_condition_that_does_not_depend_on_the_version(expression):
    assert null_warnings(expression) == []


def test_version_warning_inside_a_list():
    row = [
        {"type": "number", "key": "q"},
        {"type": "textfield", "key": "z", "conditional": {"hide": "=this.q < 5"}},
    ]
    schema = {"components": [{"type": "dynamiclist", "path": "l", "components": row}]}
    result = from_formjs(schema, locale="es")
    assert [(i.key, i.code) for i in result.warnings] == [
        ("z", "formjs.condition_null")
    ]
    assert "versión" in result.warnings[0].message


def test_version_warning_with_many_cases_is_fast():
    names = [f"n{i}" for i in range(30)]
    fields = [{"type": "number", "key": name} for name in names]
    hide = "=" + " or ".join(f"{name} < 5" for name in names)
    target = {"type": "textfield", "key": "z", "conditional": {"hide": hide}}
    result = from_formjs({"components": [*fields, target]})
    assert [issue.code for issue in result.warnings] == ["formjs.condition_null"]


@pytest.mark.parametrize(
    "subtype, function, before, limit",
    [
        ("date", "date", "2026-01-01", "2026-01-31"),
        ("time", "time", "09:00", "10:00"),
        ("datetime", "date and time", "2026-01-01T09:00", "2026-01-01T10:00"),
    ],
)
def test_converted_dates(subtype, function, before, limit):
    hide = f'=d = null or {function}(d) < {function}("{limit}")'
    source = {"type": "datetime", "key": "d", "subtype": subtype}
    target = {"type": "textfield", "key": "z", "conditional": {"hide": hide}}
    result = from_formjs({"components": [source, target]})
    assert (result.errors, result.warnings) == ([], [])

    def shown(data):
        return [field.name for field in result.form.get_visible_fields(data)] == [
            "d",
            "z",
        ]

    assert [shown({}), shown({"d": before}), shown({"d": limit})] == [
        False,
        False,
        True,
    ]
    assert to_formjs(result.form).output["components"][1]["conditional"]["hide"] == hide


@pytest.mark.parametrize(
    "expression",
    [
        '=date(d) < "2026-01-01"',
        '=date(d) < date("x")',
        "=date(d)",
        "=date(d) = date(1)",
    ],
)
def test_dates_that_cannot_be_compared(expression):
    target = {"type": "textfield", "key": "z", "conditional": {"hide": expression}}
    result = from_formjs({"components": [*SOURCES, target]})
    assert [issue.code for issue in result.errors] == ["formjs.condition_invalid"]

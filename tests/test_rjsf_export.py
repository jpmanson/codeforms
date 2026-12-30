"""Exportación a react-jsonschema-form. Los resultados se compararon con rjsf 5.24 y 6.11."""

import json

import jsonschema
import pytest

from codeforms import (
    CheckboxField,
    CheckboxGroupField,
    ContentField,
    DateField,
    DateTimeField,
    DependentOptionsConfig,
    FieldGroup,
    FileField,
    Form,
    HiddenField,
    ListField,
    NumberField,
    ObjectListField,
    RadioField,
    SelectField,
    SelectOption,
    TextareaField,
    TextField,
    TimeField,
    UrlField,
    VisibilityRule,
    form_to_json_schema,
    to_rjsf,
)
from codeforms.rjsf_export import js_pattern

COUNTRIES = [
    SelectOption(value="uy", label="Uruguay"),
    SelectOption(value="ar", label="Argentina"),
]


def export(*fields, strict=True):
    result = to_rjsf(Form(name="f", strict=strict, content=list(fields)), locale="en")
    jsonschema.Draft7Validator.check_schema(result.json_schema)
    json.dumps(result.model_dump())
    return result


def one(field, **kwargs):
    result = export(field, **kwargs)
    prop = result.json_schema["properties"][field.name]
    return prop, result.ui_schema.get(field.name, {}), result.warnings


def lost(warnings):
    return [(issue.key, issue.code, issue.message.split("'")[1]) for issue in warnings]


def accepts(result, data):
    return jsonschema.Draft7Validator(result.json_schema).is_valid(data)


def test_a_required_checkbox_is_not_checked_by_itself():
    # rjsf marca la casilla si el esquema tiene ``const``
    prop, _, _ = one(CheckboxField(name="a", label="A", required=True))
    assert prop["enum"] == [True]
    assert "const" not in prop
    assert "default" not in prop


def test_options_have_labels_and_none_is_chosen():
    prop, ui, _ = one(SelectField(name="a", label="A", options=COUNTRIES))
    assert prop["enum"] == ["uy", "ar"]
    assert "oneOf" not in prop  # rjsf elegiría la primera
    assert "default" not in prop
    assert ui["ui:enumNames"] == ["Uruguay", "Argentina"]


def test_the_blank_option_is_the_placeholder():
    options = [SelectOption(value="", label="Choose"), *COUNTRIES]
    prop, ui, _ = one(SelectField(name="a", label="A", options=options))
    assert prop["enum"] == ["uy", "ar"]
    assert ui["ui:enumNames"] == ["Uruguay", "Argentina"]
    assert ui["ui:placeholder"] == "Choose"


def test_the_time_is_not_converted_to_utc():
    prop, ui, _ = one(DateTimeField(name="a", label="A"))
    assert "format" not in prop
    assert ui["ui:options"] == {"inputType": "datetime-local"}
    prop, ui, _ = one(TimeField(name="a", label="A"))
    assert "format" not in prop
    assert ui["ui:options"] == {"inputType": "time"}


@pytest.mark.parametrize(
    "field, widget, options",
    [
        (TextareaField(name="a", label="A", rows=7), "textarea", {"rows": 7}),
        (RadioField(name="a", label="A", options=COUNTRIES), "radio", None),
        (
            CheckboxGroupField(name="a", label="A", options=COUNTRIES, inline=True),
            "checkboxes",
            {"inline": True},
        ),
        (HiddenField(name="a", label="A", value=1), "hidden", None),
        (UrlField(name="a", label="A"), "uri", None),
    ],
)
def test_widgets(field, widget, options):
    _, ui, _ = one(field)
    assert ui["ui:widget"] == widget
    assert ui.get("ui:options") == options


def test_initial_values():
    selected = [COUNTRIES[0], SelectOption(value="ar", label="A", selected=True)]
    fields = [
        TextField(name="t", label="T", default_value="x", placeholder="p"),
        HiddenField(name="h", label="H", value=1),
        CheckboxField(name="c", label="C", checked=True),
        SelectField(name="s", label="S", options=selected),
        CheckboxGroupField(name="g", label="G", options=selected),
    ]
    result = export(*fields)
    defaults = {
        name: prop.get("default")
        for name, prop in result.json_schema["properties"].items()
    }
    assert defaults == {"t": "x", "h": "1", "c": True, "s": "ar", "g": ["ar"]}
    assert result.ui_schema["t"]["ui:placeholder"] == "p"


def test_a_conditional_field_is_only_in_then():
    rule = VisibilityRule(field="c", value="ar")
    result = export(
        SelectField(name="c", label="C", options=COUNTRIES),
        TextField(name="a", label="A", required=True, visible_when=[rule]),
        TextField(name="b", label="B", visible_when=[rule]),
        TextField(name="z", label="Z"),
    )
    schema = result.json_schema
    assert list(schema["properties"]) == ["c", "z"]
    assert len(schema["allOf"]) == 1  # misma condición, un solo bloque
    assert list(schema["allOf"][0]["then"]["properties"]) == ["a", "b"]
    assert schema["allOf"][0]["then"]["required"] == ["a"]
    assert result.ui_schema["ui:order"] == ["c", "a", "b", "z"]
    assert accepts(result, {"c": "uy"})
    assert not accepts(result, {"c": "ar"})
    assert accepts(result, {"c": "ar", "a": "x"})


def test_a_hidden_field_counts_as_empty():
    # rjsf conserva "a" al ocultarlo: "b" no se tiene que mostrar por ese valor
    result = export(
        SelectField(name="c", label="C", options=COUNTRIES),
        TextField(
            name="a", label="A", visible_when=[VisibilityRule(field="c", value="ar")]
        ),
        TextField(
            name="b",
            label="B",
            required=True,
            visible_when=[VisibilityRule(field="a", value="x")],
        ),
    )
    assert accepts(result, {"c": "uy", "a": "x"})
    assert not accepts(result, {"c": "ar", "a": "x"})


def test_circular_conditions_do_not_hang():
    export(
        TextField(
            name="a", label="A", visible_when=[VisibilityRule(field="b", value="1")]
        ),
        TextField(
            name="b", label="B", visible_when=[VisibilityRule(field="a", value="1")]
        ),
    )


def test_a_condition_that_cannot_be_written_shows_the_field():
    rule = VisibilityRule(field="d", operator="gt", value="2026-01-01")
    result = export(
        DateField(name="d", label="D"),
        TextField(name="a", label="A", required=True, visible_when=[rule]),
    )
    assert "a" in result.json_schema["properties"]
    assert "required" not in result.json_schema
    assert [(i.key, i.code) for i in result.warnings] == [("a", "rjsf.condition")]


def dependent(parent, options_map, **kwargs):
    config = DependentOptionsConfig(depends_on=parent, options_map=options_map)
    return SelectField(
        name="city",
        label="City",
        required=True,
        options=[],
        dependent_options=config,
        **kwargs,
    )


def test_dependent_options():
    cities = {"uy": [SelectOption(value="1", label="Salto")], "ar": []}
    result = export(
        SelectField(name="c", label="C", options=COUNTRIES), dependent("c", cities)
    )
    assert not result.warnings
    # Por valor: por posición, la etiqueta sería la de otra opción
    assert result.ui_schema["city"]["ui:enumNames"] == {"1": "Salto"}
    assert not accepts(result, {"c": "uy"})
    assert not accepts(result, {"c": "uy", "city": "2"})
    assert accepts(result, {"c": "uy", "city": "1"})
    assert accepts(result, {"c": "ar"})  # sin opciones no se exige


@pytest.mark.parametrize(
    "parent, key, value",
    [
        (CheckboxField(name="p", label="P"), "true", True),
        (NumberField(name="p", label="P"), "2", 2),
    ],
)
def test_dependent_options_of_other_types(parent, key, value):
    result = export(parent, dependent("p", {key: COUNTRIES, "zz": COUNTRIES}))
    assert not accepts(result, {"p": value})
    assert accepts(result, {"p": value, "city": "uy"})
    assert accepts(result, {})


def test_options_that_depend_on_several_values_are_all_shown():
    result = export(
        CheckboxGroupField(name="p", label="P", options=COUNTRIES),
        dependent("p", {"uy": COUNTRIES, "ar": []}),
    )
    assert [i.code for i in result.warnings] == ["rjsf.dependent_options"]
    assert not accepts(result, {"p": ["uy"]})
    assert accepts(result, {"p": ["ar"]})


def test_rows_of_an_object_list():
    result = export(
        ObjectListField(
            name="items",
            label="Items",
            fields=[
                TextareaField(name="n", label="N"),
                TextField(
                    name="x",
                    label="X",
                    required=True,
                    visible_when=[VisibilityRule(field="n", value="1")],
                ),
                FileField(name="f", label="F", max_size=5),
            ],
        )
    )
    assert result.ui_schema["items"]["items"]["n"]["ui:widget"] == "textarea"
    assert result.ui_schema["items"]["items"]["ui:order"] == ["n", "x", "f"]
    assert not accepts(result, {"items": [{"n": "1"}]})
    assert accepts(result, {"items": [{"n": "2"}]})
    assert lost(result.warnings) == [("items.f", "rjsf.not_checked", "max_size")]


def test_files():
    prop, ui, warnings = one(
        FileField(name="a", label="A", accept=".pdf", max_size=9, required=True)
    )
    assert prop == {"type": "string", "format": "data-url", "title": "A"}
    assert ui == {"ui:options": {"accept": ".pdf"}}
    assert [item[2] for item in lost(warnings)] == ["accept", "max_size"]


def test_required_files_do_not_start_with_an_empty_one():
    result = export(FileField(name="a", label="A", multiple=True, required=True))
    assert "minItems" not in result.json_schema["properties"]["a"]
    assert not accepts(result, {"a": []})


def test_an_optional_list_can_be_empty():
    # Con ``minItems``, rjsf agrega filas vacías que después no deja enviar
    prop, _, warnings = one(ListField(name="a", label="A", min_items=2))
    assert "minItems" not in prop
    assert lost(warnings) == [("a", "rjsf.not_checked", "min_items")]
    prop, _, _ = one(ListField(name="a", label="A", min_items=2, required=True))
    assert prop["minItems"] == 2


@pytest.mark.parametrize(
    "pattern, expected",
    [
        (r"^[\w.]+\@x", r"^[\w.]+@x"),
        (r"a\-b", r"a\x2db"),
        (r"^\d{2}\/\d$", r"^\d{2}\/\d$"),
        (r"(?:a|b)(?=c)(?!d)(?<=c)(?<!e)", r"(?:a|b)(?=c)(?!d)(?<=c)(?<!e)"),
        (r"\\\-", r"\\\x2d"),
        (r"(?i)a", None),
        (r"(?P<n>a)", None),
        (r"\Aa\Z", None),
        (r"a++", None),
        (r"\++", r"\++"),
    ],
)
def test_js_pattern(pattern, expected):
    assert js_pattern(pattern) == expected


def test_a_pattern_that_only_python_accepts():
    # Con uno inválido, rjsf rechaza cualquier dato
    prop, _, warnings = one(TextField(name="a", label="A", pattern="(?i)a"))
    assert "pattern" not in prop
    assert lost(warnings) == [("a", "rjsf.not_checked", "pattern")]


def test_what_is_not_exported():
    result = export(
        FieldGroup(title="G", fields=[DateField(name="d", label="D")]),
        ContentField(name="note", content="Hi"),
        SelectField(name="s", label="S", options=[]),
    )
    assert list(result.json_schema["properties"]) == ["d"]
    assert [i.code for i in result.warnings] == ["rjsf.group", "rjsf.content"]


def test_locale():
    form = Form(name="f", content=[ContentField(name="a", content="x")])
    result = to_rjsf(form, locale="es")
    assert result.ui_schema["ui:submitButtonOptions"] == {"submitText": "Enviar"}
    assert result.warnings[0].message == "Los textos fijos no se exportan"


def test_the_form_and_its_json_schema_do_not_change():
    form = Form(
        name="f",
        strict=True,
        content=[
            CheckboxField(name="a", label="A", required=True),
            SelectField(name="s", label="S", options=COUNTRIES),
        ],
    )
    before = form.model_dump_json(), form_to_json_schema(form)
    to_rjsf(form)
    assert (form.model_dump_json(), form_to_json_schema(form)) == before


def test_a_common_form():
    result = export(TextField(name="a", label="A", required=True), strict=False)
    assert result.json_schema["required"] == ["a"]


def test_repeated_values_in_a_condition():
    # ``enum`` no admite repetidos: el esquema entero era inválido
    rule = VisibilityRule(field="a", operator="in", value=["1", "1", 1, True])
    form = Form(
        name="f",
        content=[
            TextField(name="a", label="A"),
            TextField(name="b", label="B", required=True, visible_when=[rule]),
        ],
    )
    schema = form_to_json_schema(form)
    assert schema["allOf"][0]["if"]["properties"]["a"] == {"enum": ["1", 1, True]}

"""Importación de JSON Schema."""

import copy
import json
import random
from datetime import date
from enum import Enum
from typing import List, Optional

import pytest
from jsonschema import Draft7Validator
from pydantic import BaseModel, EmailStr, Field

from codeforms import (
    CheckboxField,
    DateField,
    DateTimeField,
    EmailField,
    FileField,
    Form,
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
    from_json_schema,
    validate_submission,
)


def convert(properties, **extra):
    return from_json_schema({"type": "object", "properties": properties, **extra})


def field(schema, **extra):
    result = convert({"a": schema}, **extra)
    assert not result.errors, result.errors
    return result.form.fields[0]


def codes(issues):
    return [(issue.path, issue.code) for issue in issues]


# --- Campos ---


@pytest.mark.parametrize(
    "schema, expected",
    [
        ({"type": "string"}, TextField),
        ({"type": "string", "format": "email"}, EmailField),
        ({"type": "string", "format": "uri"}, UrlField),
        ({"type": "string", "format": "date"}, DateField),
        ({"type": "string", "format": "date-time"}, DateTimeField),
        ({"type": "string", "format": "time"}, TimeField),
        ({"type": "string", "contentEncoding": "base64"}, FileField),
        ({"type": "string", "enum": ["x"]}, SelectField),
        ({"const": "x"}, SelectField),
        ({"oneOf": [{"const": "x", "title": "X"}, {"const": "y"}]}, SelectField),
        ({"type": "number"}, NumberField),
        ({"type": "integer"}, NumberField),
        ({"type": "boolean"}, CheckboxField),
        ({"type": "array", "items": {"type": "string"}}, ListField),
        ({"type": "array", "items": {"enum": ["x", "y"]}}, SelectField),
        (
            {"type": "array", "items": {"properties": {"b": {"type": "string"}}}},
            ObjectListField,
        ),
        ({"minLength": 2}, TextField),
    ],
)
def test_each_type_has_a_field(schema, expected):
    assert type(field(schema)) is expected


def test_annotations():
    result = field(
        {
            "type": "string",
            "title": "T",
            "description": "D",
            "default": "x",
            "readOnly": True,
        }
    )
    assert (result.label, result.help_text) == ("T", "D")
    assert (result.default_value, result.readonly) == ("x", True)
    assert field({"type": "string"}).label == "a"
    labels = field({"oneOf": [{"const": "x", "title": "Equis"}, {"const": "y"}]})
    assert [option.label for option in labels.options] == ["Equis", "y"]


@pytest.mark.parametrize(
    "schema",
    [
        {"type": ["string", "null"]},
        {"anyOf": [{"type": "string"}, {"type": "null"}]},
        {"enum": ["x", None]},
    ],
)
def test_nullable_is_optional(schema):
    assert not field(schema, required=["a"]).required


class Color(Enum):
    rojo = "rojo"
    azul = "azul"


class Item(BaseModel):
    nombre: str = Field(min_length=1)
    cantidad: int = Field(gt=0)


class Order(BaseModel):
    email: EmailStr
    color: Color = Color.rojo
    otro: Optional[Color] = None
    entrega: Optional[date] = None
    total: float = Field(1.5, gt=0, le=10, title="Total", description="En pesos")
    urgente: bool = False
    items: List[Item] = Field(min_length=1)


def test_pydantic_model():
    result = from_json_schema(Order.model_json_schema())
    assert (result.errors, result.warnings) == ([], [])
    form = result.form
    assert form.name == "Order" and form.strict
    assert [f.name for f in form.fields if f.required] == ["email", "items"]
    # El nombre de la clase referida no es la etiqueta del campo
    assert form.fields[1].label == "color" and form.fields[1].default_value == "rojo"

    sent = {"email": "a@example.com", "color": "azul", "otro": "", "total": "2.5"}
    good = validate_submission(
        form, {**sent, "items": '[{"nombre": "x", "cantidad": "2"}]'}
    )
    order = Order.model_validate(good["data"])
    assert (order.color, order.total, order.items[0].cantidad) == (Color.azul, 2.5, 2)
    bad = validate_submission(form, {**sent, "total": 0, "items": [{"cantidad": 0}]})
    assert [e["field"] for e in bad["errors"]] == [
        "total",
        "items[0].nombre",
        "items[0].cantidad",
    ]


# --- Las mismas reglas que el esquema ---

NUMBERS = [-2, 0, 0.5, 1, 1.5, 2, 3, 4, 5, 6, 7, 10]


@pytest.mark.parametrize(
    "schema, values",
    [
        ({"type": "integer"}, NUMBERS),
        ({"type": "integer", "minimum": 1, "maximum": 5}, NUMBERS),
        ({"type": "integer", "minimum": 0.5}, NUMBERS),
        ({"type": "integer", "multipleOf": 0.5}, NUMBERS),
        ({"type": "integer", "multipleOf": 1.5}, NUMBERS),
        ({"type": "integer", "exclusiveMinimum": 1, "exclusiveMaximum": 5}, NUMBERS),
        ({"type": "number", "exclusiveMinimum": 0, "maximum": 5}, NUMBERS),
        ({"type": "number", "multipleOf": 2, "minimum": 1}, NUMBERS),
        ({"type": "number", "multipleOf": 0.5, "minimum": -2}, NUMBERS),
        (
            {"type": "string", "minLength": 2, "maxLength": 3},
            ["a", "ab", "abc", "abcd"],
        ),
        ({"type": "string", "pattern": "b"}, ["b", "ab", "a"]),
        ({"type": "string", "pattern": "^b"}, ["b", "ab", "bc"]),
        ({"type": "string", "pattern": "^a|b$"}, ["ax", "xb", "xax"]),
        ({"type": "string", "enum": ["x", "y"]}, ["x", "y", "z"]),
        ({"const": "x"}, ["x", "y"]),
        ({"type": "boolean"}, [True, False]),
        ({"const": True}, [True, False]),
        (
            {"type": "array", "items": {"enum": ["x", "y", "z"]}, "minItems": 2},
            [["x"], ["x", "y"], ["x", "w"]],
        ),
        (
            {"type": "array", "items": {"type": "string"}, "maxItems": 1},
            [["x"], ["x", "y"]],
        ),
        (
            {
                "type": "array",
                "items": {"properties": {"b": {"type": "integer"}}, "required": ["b"]},
            },
            [[{"b": 1}], [{"b": 1.5}], [{}]],
        ),
    ],
)
def test_form_and_schema_agree(schema, values):
    full = {"type": "object", "properties": {"a": schema}, "required": ["a"]}
    form = from_json_schema(full).form
    exported = form.export("json_schema")["output"]
    for value in values:
        expected = Draft7Validator(full).is_valid({"a": value})
        assert validate_submission(form, {"a": value})["success"] is expected, value
        assert Draft7Validator(exported).is_valid({"a": value}) is expected, value


def test_exclusive_limits_of_draft_4():
    result = field({"type": "number", "minimum": 1, "exclusiveMinimum": True, "maximum": 5,
                    "exclusiveMaximum": False})  # fmt: skip
    assert (result.min_value, result.max_value) == (None, 5)
    assert [(rule.type, rule.value) for rule in result.validation_rules] == [("gt", 1)]


# --- Ida y vuelta ---


def options(*values):
    return [SelectOption(value=value, label=value) for value in values]


def test_round_trip():
    def when(*rules):
        return {"required": True, "visible_when": list(rules)}

    def rule(name, operator, value=None):
        return VisibilityRule(field=name, operator=operator, value=value)

    form = Form(
        name="f",
        strict=True,
        content=[
            TextField(name="t", label="T", required=True, minlength=1, pattern="^a"),
            EmailField(
                name="e",
                label="E",
                validation_rules=[
                    ValidationRule(type="maxlength", value=9, message="m")
                ],
            ),
            NumberField(name="n", label="N", min_value=1, max_value=9, step=1),
            CheckboxField(name="k", label="K", required=True),
            CheckboxField(name="j", label="J"),
            SelectField(
                name="s", label="S", options=options("x", "y"), default_value="x"
            ),
            SelectField(
                name="m",
                label="M",
                options=options("x", "y"),
                multiple=True,
                max_selected=2,
            ),
            ObjectListField(
                name="l",
                label="L",
                min_items=1,
                fields=[
                    TextField(name="p", label="P", required=True),
                    TextField(name="q", label="Q", **when(rule("p", "equals", "z"))),
                ],
            ),
            TextField(name="c1", label="1", **when(rule("s", "equals", "x"))),
            TextField(name="c2", label="2", **when(rule("s", "not_equals", "x"))),
            TextField(name="c3", label="3", **when(rule("s", "not_in", ["x"]))),
            TextField(
                name="c4",
                label="4",
                **when(rule("n", "gte", 5), rule("j", "equals", False)),
            ),
            TextField(name="c5", label="5", **when(rule("m", "contains", "x"))),
            TextField(name="c6", label="6", **when(rule("m", "not_contains", "x"))),
            TextField(name="c7", label="7", **when(rule("t", "is_empty"))),
            TextField(name="c8", label="8", **when(rule("t", "is_not_empty"))),
            TextField(
                name="c9",
                label="9",
                **when(
                    VisibilityRule(any_of=[rule("s", "in", ["x"]), rule("n", "lt", 3)])
                ),
            ),
        ],
    )
    schema = form.export("json_schema")["output"]
    result = from_json_schema(json.dumps(schema))
    assert not result.errors
    assert {issue.code for issue in result.warnings} == {"schema.shown_when_required"}
    assert result.form.export("json_schema")["output"] == schema
    for before, after in zip(form.fields, result.form.fields):
        assert type(after) is type(before)
        assert after.visible_when == before.visible_when, before.name


def test_result_is_deterministic_and_survives_json():
    first, second = (from_json_schema(Order.model_json_schema()).form for _ in range(2))
    assert first.model_dump_json() == second.model_dump_json()
    assert Form.loads(first.model_dump_json()) == first


# --- Condiciones ---

TIPO = {"enum": ["a", "b"]}


def test_field_declared_in_then():
    result = convert(
        {"tipo": TIPO},
        **{
            "if": {"properties": {"tipo": {"const": "b"}}, "required": ["tipo"]},
            "then": {
                "properties": {"motivo": {"type": "string"}},
                "required": ["motivo"],
            },
        },
    )
    assert (result.errors, result.warnings) == ([], [])
    form = result.form
    assert validate_submission(form, {"tipo": "a"})["success"]
    assert not validate_submission(form, {"tipo": "b"})["success"]


def test_condition_without_required_also_holds_when_missing():
    schema = {
        "type": "object",
        "properties": {
            "tipo": TIPO,
            "x": {"type": "string"},
            "si": {"type": "boolean"},
        },
        "allOf": [
            {
                "if": {"properties": {"tipo": {"const": "b"}}},
                "then": {"required": ["x"]},
            }
        ],
    }
    form = from_json_schema(schema).form
    for data in ({}, {"tipo": "a"}, {"tipo": "b"}, {"tipo": "b", "x": "1"}):
        expected = Draft7Validator(schema).is_valid(data)
        assert validate_submission(form, data)["success"] is expected, data


@pytest.mark.parametrize("keyword", ["dependentRequired", "dependencies"])
def test_dependent_required(keyword):
    text = {"type": "string"}
    result = convert({"a": text, "b": text}, **{keyword: {"a": ["b"]}})
    assert codes(result.warnings) == [("b", "schema.shown_when_required")]
    assert validate_submission(result.form, {})["success"]
    assert not validate_submission(result.form, {"a": "x"})["success"]


def test_conditions_that_cannot_be_expressed():
    text = {"type": "string"}
    condition = {
        "if": {"properties": {"a": {"pattern": "x"}}},
        "then": {"required": ["b"]},
    }
    result = convert({"a": text, "b": text}, allOf=[condition])
    assert codes(result.warnings) == [("", "schema.condition_ignored")]
    assert not result.form.fields[1].required
    # Acá se perdería un campo: es un error
    condition["then"] = {"properties": {"c": text}, "required": ["c"]}
    assert convert({"a": text}, allOf=[condition]).form is None


def test_a_field_required_in_two_cases():
    text = {"type": "string"}

    def when(value):
        test = {"properties": {"tipo": {"const": value}}, "required": ["tipo"]}
        return {"if": test, "then": {"required": ["x"]}}

    schema = {
        "type": "object",
        "properties": {"tipo": {"enum": ["a", "b", "c"]}, "x": text},
        "allOf": [when("a"), when("b")],
    }
    form = from_json_schema(schema).form
    for data in ({}, {"tipo": "a"}, {"tipo": "b"}, {"tipo": "c"}):
        expected = Draft7Validator(schema).is_valid(data)
        assert validate_submission(form, data)["success"] is expected, data


# --- Lo que no tiene equivalente ---


@pytest.mark.parametrize(
    "schema, code",
    [
        ({"type": "object", "properties": {}}, "schema.nested_object"),
        ({"type": "object"}, "schema.nested_object"),
        ({}, "schema.unknown_type"),
        (True, "schema.unknown_type"),
        ({"type": "array"}, "schema.unknown_type"),
        (
            {"type": "array", "items": {"type": "array", "items": {}}},
            "schema.nested_list",
        ),
        ({"type": ["string", "number"]}, "schema.unsupported"),
        ({"anyOf": [{"type": "string"}, {"type": "number"}]}, "schema.unsupported"),
        ({"allOf": [{"minLength": 1}, {"minLength": 2}]}, "schema.unsupported"),
        ({"$ref": "https://example.com/a.json"}, "schema.reference"),
        ({"$ref": "#/$defs/nada"}, "schema.reference"),
        ({"$ref": "#/properties/a"}, "schema.recursive"),
        ({"type": "string", "pattern": "("}, "schema.invalid_value"),
        ({"type": "number", "minimum": "x"}, "schema.invalid_value"),
        ({"type": "string", "minLength": -1}, "schema.invalid_value"),
        ({"type": "string", "format": "email", "default": "x"}, "schema.invalid_value"),
    ],
)
def test_errors(schema, code):
    result = convert({"a": schema})
    assert result.form is None
    assert codes(result.errors) == [("a", code)]


@pytest.mark.parametrize(
    "schema, path, code",
    [
        ({"type": "string", "format": "uuid"}, "a", "schema.format"),
        ({"type": "integer", "enum": [1, 2]}, "a", "schema.options_as_text"),
        ({"type": "string", "raro": 1}, "a", "schema.ignored"),
        (
            {"type": "array", "items": {"type": "integer"}},
            "a[]",
            "schema.integer_items",
        ),
        (
            {"type": "array", "items": {"type": "string", "minLength": 2}},
            "a[]",
            "schema.ignored",
        ),
    ],
)
def test_warnings(schema, path, code):
    result = convert({"a": schema})
    assert result.form is not None
    assert codes(result.warnings) == [(path, code)]


def test_errors_inside_a_list_and_locale():
    schema = {"properties": {"a": {"items": {"properties": {"b": {"type": "object"}}}}}}
    result = from_json_schema(schema, locale="es")
    assert codes(result.errors) == [("a[].b", "schema.nested_object")]
    assert "No se admiten" in result.errors[0].message


def test_missing_property():
    assert codes(convert({}, required=["z"]).errors) == [
        ("z", "schema.missing_property")
    ]


@pytest.mark.parametrize(
    "schema", ["no es json", "[]", "{}", [], None, {"type": "string"}]
)
def test_not_an_object(schema):
    assert codes(from_json_schema(schema).errors) == [("", "schema.not_an_object")]


def test_root_reference():
    schema = {
        "$ref": "#/$defs/M",
        "$defs": {
            "M": {
                "title": "M",
                "type": "object",
                "properties": {"a": {"type": "string"}},
            }
        },
    }
    assert from_json_schema(schema).form.name == "M"


def test_small_schema_that_expands_too_much():
    definitions = {"d0": {"type": "string"}}
    for i in range(1, 40):
        definitions[f"d{i}"] = {"allOf": [{"$ref": f"#/$defs/d{i - 1}"}] * 2}
    result = convert({"a": {"$ref": "#/$defs/d39"}}, **{"$defs": definitions})
    assert codes(result.errors) == [("a", "schema.too_complex")]
    nested = {"type": "string"}
    for _ in range(5000):
        nested = {"allOf": [nested]}
    assert codes(convert({"a": nested}).errors) == [("a", "schema.too_complex")]


def test_malformed_schemas_never_raise():
    base = Order.model_json_schema()
    base["allOf"] = [
        {
            "if": {"properties": {"color": {"const": "azul"}}, "required": ["color"]},
            "then": {"required": ["otro"]},
        }
    ]
    base["dependentRequired"] = {"color": ["otro"]}
    junk = [
        None,
        True,
        0,
        -1,
        1e999,
        "x",
        "",
        [],
        [1],
        [None],
        {},
        {"a": 1},
        [{}],
        ["x", "x"],
    ]
    keywords = [
        "type", "enum", "const", "items", "allOf", "anyOf", "$ref", "pattern", "format",
        "minimum", "exclusiveMinimum", "multipleOf", "minLength", "minItems", "maxItems",
        "required", "properties", "if", "then", "else", "default", "title", "not",
    ]  # fmt: skip
    chance = random.Random(1)

    def containers(value):
        found = [value] if isinstance(value, (dict, list)) else []
        for item in value.values() if isinstance(value, dict) else value:
            if isinstance(item, (dict, list)):
                found += containers(item)
        return found

    for _ in range(3000):
        schema = copy.deepcopy(base)
        for _ in range(chance.randint(1, 3)):
            target = chance.choice(containers(schema))
            value = copy.deepcopy(chance.choice(junk))
            if isinstance(target, list):
                target.append(value)
            elif target and chance.random() < 0.6:
                target[chance.choice(list(target))] = value
            else:
                target[chance.choice(keywords)] = value
        try:
            result = from_json_schema(schema)
        except Exception as error:
            raise AssertionError(schema) from error
        assert (result.form is None) == bool(result.errors)

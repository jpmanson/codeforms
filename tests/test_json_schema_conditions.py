"""El JSON Schema exige un campo condicional en los mismos casos que el servidor."""

import pytest
from jsonschema import Draft7Validator

from codeforms import (
    CheckboxField,
    CheckboxGroupField,
    DateField,
    DependentOptionsConfig,
    Form,
    NumberField,
    ObjectListField,
    RadioField,
    SelectField,
    SelectOption,
    TextField,
    VisibilityRule,
    validate_submission,
)


def rule(operator, value=None, field="a"):
    return VisibilityRule(field=field, operator=operator, value=value)


def options(*values):
    return [SelectOption(value=value, label=value) for value in values]


def target(*rules, **extra):
    return TextField(
        name="x", label="X", required=True, visible_when=list(rules), **extra
    )


def make(*content, strict=True):
    return Form(name="f", strict=strict, content=list(content))


def accepts(form, data):
    schema = form.export("json_schema")["output"]
    Draft7Validator.check_schema(schema)
    return Draft7Validator(schema).is_valid(data)


TEXT = TextField(name="a", label="A")
NUMBER = NumberField(name="a", label="A")
CHECK = CheckboxField(name="a", label="A")
GROUP = CheckboxGroupField(name="a", label="A", options=options("p", "q"))
TEXTS = [{}, {"a": "p"}, {"a": "q"}, {"a": ""}]
NUMBERS = [{}, {"a": 1}, {"a": 2}, {"a": 3.5}]
CHECKS = [{}, {"a": True}, {"a": False}]
GROUPS = [{}, {"a": []}, {"a": ["p"]}, {"a": ["q"]}, {"a": ["p", "q"]}]


@pytest.mark.parametrize("strict", [True, False])
@pytest.mark.parametrize(
    "source, rules, samples",
    [
        (TEXT, [rule("equals", "p")], TEXTS),
        (TEXT, [rule("equals", None)], TEXTS[:3]),
        (TEXT, [rule("not_equals", "p")], TEXTS),
        (TEXT, [rule("in", ["p", "z"])], TEXTS),
        (TEXT, [rule("in", [])], TEXTS),
        (TEXT, [rule("not_in", ["p", "z"])], TEXTS),
        (TEXT, [rule("not_in", [])], TEXTS),
        (TEXT, [rule("is_empty")], TEXTS),
        (TEXT, [rule("is_not_empty")], TEXTS),
        (TEXT, [rule("unknown")], TEXTS),
        (TEXT, [rule("not_equals", "p"), rule("is_not_empty")], TEXTS),
        (TEXT, [VisibilityRule(any_of=[rule("equals", "p"), rule("is_empty")])], TEXTS),
        (NUMBER, [rule("gt", 2)], NUMBERS),
        (NUMBER, [rule("gte", 2)], NUMBERS),
        (NUMBER, [rule("lt", 2)], NUMBERS),
        (NUMBER, [rule("lte", 2)], NUMBERS),
        (CHECK, [rule("equals", True)], CHECKS),
        (CHECK, [rule("equals", False)], CHECKS),
        (CHECK, [rule("not_equals", True)], CHECKS),
        (GROUP, [rule("contains", "p")], GROUPS),
        (GROUP, [rule("not_contains", "p")], GROUPS),
        (GROUP, [rule("is_empty")], GROUPS),
    ],
)
def test_schema_and_server_agree(strict, source, rules, samples):
    form = make(source, target(*rules), strict=strict)
    for data in samples:
        for sent in (data, {**data, "x": "1"}):
            result = validate_submission(form, sent, respect_visibility=True)
            assert accepts(form, sent) is result["success"], sent


def test_only_conditional_fields_move_out_of_required():
    form = make(
        TextField(name="a", label="A", required=True),
        target(rule("equals", "p")),
        TextField(
            name="y", label="Y", required=True, visible_when=[rule("equals", "p")]
        ),
    )
    schema = form.export("json_schema")["output"]
    assert schema["required"] == ["a"]
    assert schema["allOf"] == [
        {
            "if": {"properties": {"a": {"const": "p"}}, "required": ["a"]},
            "then": {"required": ["x", "y"]},
        }
    ]


def test_conditions_that_cannot_be_expressed_leave_the_field_optional():
    date_rule = rule("gt", "2026-01-01")
    for rules in ([date_rule], [VisibilityRule(any_of=[date_rule, rule("is_empty")])]):
        schema = make(DateField(name="a", label="A"), target(*rules)).export(
            "json_schema"
        )
        assert not {"required", "allOf"} & set(schema["output"])


def test_conditions_inside_a_list():
    form = make(
        ObjectListField(name="l", label="L", fields=[TEXT, target(rule("equals", "p"))])
    )
    for row in ({"a": "q"}, {"a": "p"}, {"a": "p", "x": "1"}):
        data = {"l": [row]}
        assert accepts(form, data) is validate_submission(form, data)["success"], row


@pytest.mark.parametrize(
    "parent, samples",
    [
        (
            SelectField(name="a", label="A", options=options("p", "q", "r")),
            ["p", "q", "r"],
        ),
        (
            RadioField(name="a", label="A", options=options("p", "q", "r")),
            ["p", "q", "r"],
        ),
        (
            CheckboxGroupField(name="a", label="A", options=options("p", "q", "r")),
            [["p"], ["r"], ["q", "r"]],
        ),
    ],
)
def test_required_dependent_options(parent, samples):
    config = DependentOptionsConfig(
        depends_on="a", options_map={"p": options("1", "2"), "q": options("1"), "r": []}
    )
    child = SelectField(
        name="x", label="X", required=True, options=[], dependent_options=config
    )
    form = make(parent, child)
    assert accepts(form, {}) and validate_submission(form, {})["success"]
    for value in samples:
        data = {"a": value}
        assert accepts(form, data) is validate_submission(form, data)["success"], data
    # "2" solo está en options_map
    assert accepts(form, {"a": samples[0], "x": "2"})


def test_dependent_options_of_a_checkbox():
    config = DependentOptionsConfig(depends_on="a", options_map={"false": options("1")})
    child = SelectField(
        name="x", label="X", required=True, options=[], dependent_options=config
    )
    form = make(CHECK, child)
    for data in CHECKS:
        assert accepts(form, data) is validate_submission(form, data)["success"], data


def test_read_only_fields_are_not_required_in_strict_forms():
    field = TextField(name="a", label="A", required=True, readonly=True)
    assert "required" not in make(field).export("json_schema")["output"]
    assert make(field, strict=False).export("json_schema")["output"]["required"] == [
        "a"
    ]


@pytest.mark.parametrize(
    "limits, expected",
    [
        ({"step": 2}, 2),
        ({"step": 2, "min_value": 4}, 2),
        ({"step": 0.1, "min_value": 0.3}, 0.1),
        ({"step": 2, "min_value": 1}, None),
        ({"step": 0}, None),
    ],
)
def test_step_counts_from_the_minimum(limits, expected):
    form = make(NumberField(name="a", label="A", **limits))
    schema = form.export("json_schema")["output"]
    assert schema["properties"]["a"].get("multipleOf") == expected
    Draft7Validator.check_schema(schema)


def test_schema_accepts_what_the_server_accepts_with_step_and_minimum():
    form = make(NumberField(name="a", label="A", step=2, min_value=1))
    for value in (1, 3, 5):
        assert validate_submission(form, {"a": value})["success"]
        assert accepts(form, {"a": value})

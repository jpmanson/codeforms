"""Exportación a form-js."""

import pytest

from codeforms import (
    CheckboxField,
    CheckboxGroupField,
    DateField,
    DateTimeField,
    EmailField,
    FieldGroup,
    FileField,
    Form,
    FormStep,
    HiddenField,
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
    from_formjs,
    to_formjs,
    validate_submission,
)


def options(*values):
    return [SelectOption(value=value, label=value.upper()) for value in values]


def rule(name, operator, value=None):
    return VisibilityRule(field=name, operator=operator, value=value)


def export(*content):
    return to_formjs(Form(name="f", strict=True, content=list(content)))


def component(field):
    result = export(field)
    assert not result.errors, result.errors
    return result.output["components"][0]


def codes(issues):
    return [(issue.key, issue.code) for issue in issues]


SOURCES = [
    TextField(name="t", label="T"),
    NumberField(name="n", label="N"),
    CheckboxField(name="k", label="K"),
    SelectField(name="s", label="S", options=options("a", "b")),
    SelectField(name="m", label="M", options=options("a", "b"), multiple=True),
    DateField(name="d", label="D"),
]


def hide(*rules):
    result = export(*SOURCES, TextField(name="c", label="C", visible_when=list(rules)))
    assert not result.errors, result.errors
    return result.output["components"][-1]["conditional"]["hide"]


@pytest.mark.parametrize(
    "field, expected",
    [
        (TextField(name="a", label="A"), {"type": "textfield"}),
        (
            EmailField(name="a", label="A"),
            {"type": "textfield", "validate": {"validationType": "email"}},
        ),
        (
            UrlField(name="a", label="A"),
            {"type": "textfield", "properties": {"type": "url"}},
        ),
        (TextareaField(name="a", label="A", rows=3), {"type": "textarea"}),
        (
            NumberField(name="a", label="A", min_value=1, max_value=5, step=1),
            {"type": "number", "decimalDigits": 0, "validate": {"min": 1, "max": 5}},
        ),
        (
            NumberField(name="a", label="A", step=0.25),
            {"decimalDigits": 2, "increment": 0.25},
        ),
        (
            NumberField(name="a", label="A", step=5),
            {"decimalDigits": 0, "increment": 5},
        ),
        (DateField(name="a", label="A"), {"subtype": "date", "dateLabel": "A"}),
        (DateTimeField(name="a", label="A"), {"subtype": "datetime", "dateLabel": "A"}),
        (TimeField(name="a", label="A"), {"subtype": "time", "timeLabel": "A"}),
        (
            CheckboxField(name="a", label="A", required=True),
            {"type": "checkbox", "validate": {"required": True}},
        ),
        (
            CheckboxGroupField(name="a", label="A", options=options("x")),
            {"type": "checklist"},
        ),
        (RadioField(name="a", label="A", options=options("x")), {"type": "radio"}),
        (
            SelectField(name="a", label="A", options=options("x"), default_value="x"),
            {
                "type": "select",
                "defaultValue": "x",
                "values": [{"label": "X", "value": "x"}],
            },
        ),
        (
            SelectField(
                name="a",
                label="A",
                options=options("x"),
                multiple=True,
                default_value=["x"],
            ),
            {"type": "taglist", "defaultValue": ["x"]},
        ),
        (
            FileField(name="a", label="A", accept=".pdf", multiple=True),
            {"type": "filepicker", "accept": ".pdf", "multiple": True},
        ),
    ],
)
def test_each_field_has_a_component(field, expected):
    result = component(field)
    assert result["key"] == "a"
    assert {key: result.get(key) for key in expected} == expected


def test_pattern_is_anchored_like_in_codeforms():
    validate = component(TextField(name="a", label="A", pattern="x|y"))["validate"]
    assert validate == {"pattern": "^(?:x|y)", "validationType": "custom"}


def test_validation_rules():
    rules = [
        ValidationRule(type="regex", value="b$", message="Termina en b"),
        ValidationRule(type="maxlength", value=5, message="m"),
        ValidationRule(type="gt", value=5, message="m"),
    ]
    result = export(TextField(name="a", label="A", validation_rules=rules))
    assert result.output["components"][0]["validate"] == {
        "pattern": "b$",
        "patternErrorMessage": "Termina en b",
        "validationType": "custom",
        "maxLength": 5,
    }
    assert codes(result.warnings) == [("a", "formjs.not_checked")]


# Estas expresiones se compararon con form-js 2.3: no dan null con ningún valor, porque
# según la versión null oculta el campo o lo muestra.
@pytest.mark.parametrize(
    "rules, expected",
    [
        ([rule("t", "equals", 'a"b')], '=t != "a\\"b"'),
        ([rule("t", "is_empty")], '=t != null and t != ""'),
        ([rule("n", "is_not_empty")], "=n = null"),
        ([rule("n", "gte", 5)], "=n = null or n < 5"),
        ([rule("k", "equals", True)], "=k != true"),
        ([rule("s", "in", ["a", "b"])], '=s = null or not(s in ("a", "b"))'),
        ([rule("m", "contains", "a")], '=m = null or not(list contains(m, "a"))'),
        ([rule("m", "not_contains", "a")], '=m != null and list contains(m, "a")'),
        ([rule("m", "is_empty")], "=m != null and count(m) != 0"),
        ([rule("d", "gt", "2026-01-01")], '=d = null or date(d) <= date("2026-01-01")'),
        # Sin paréntesis, form-js leería n in ((0) or k = false)
        (
            [rule("n", "not_in", [0]), rule("k", "equals", True)],
            "=(n in (0)) or k != true",
        ),
        (
            [VisibilityRule(any_of=[rule("n", "lt", 1), rule("t", "equals", "x")])],
            '=(n = null or n >= 1) and t != "x"',
        ),
    ],
)
def test_conditions(rules, expected):
    assert hide(*rules) == expected
    # Lo exportado no depende de la versión de form-js
    target = TextField(name="c", label="C", visible_when=rules)
    assert from_formjs(export(*SOURCES, target).output).warnings == []


def test_condition_with_an_invalid_date():
    target = TextField(name="c", label="C", visible_when=[rule("d", "gt", "ayer")])
    assert codes(export(*SOURCES, target).errors) == [
        ("c", "formjs.condition_not_exported")
    ]


@pytest.mark.parametrize(
    "condition",
    [
        rule("n", "equals", "x"),  # otro tipo: FEEL daría null
        rule("s", "in", []),
        rule("m", "equals", "a"),
    ],
)
def test_condition_that_cannot_be_written(condition):
    result = export(*SOURCES, TextField(name="c", label="C", visible_when=[condition]))
    assert result.output is None
    assert codes(result.errors) == [("c", "formjs.condition_not_exported")]


def test_condition_on_a_missing_field():
    result = export(
        TextField(name="c", label="C", visible_when=[rule("z", "is_empty")])
    )
    assert codes(result.errors) == [("c", "formjs.condition_unknown")]


def test_what_form_js_does_not_have():
    result = export(
        FormStep(title="Uno", content=[TextField(name="a", label="A")]),
        FormStep(
            title="Dos",
            content=[
                HiddenField(name="h", label=""),
                NumberField(name="n", label="N", min_value=1, step=2),
                DateField(name="d", label="D", min_date="2026-01-01"),
            ],
        ),
    )
    assert result.errors == []
    assert codes(result.warnings) == [
        (None, "formjs.step_as_group"),
        (None, "formjs.step_as_group"),
        ("h", "formjs.hidden_field"),
        ("n", "formjs.not_checked"),
        ("d", "formjs.not_checked"),
    ]
    assert [c["type"] for c in result.output["components"]] == ["group", "group"]


def test_text_read_as_an_expression_and_invalid_key():
    result = to_formjs(
        Form(
            name="f",
            content=[
                TextField(name="a", label="=1 + 1"),
                TextField(name="b-c", label="B"),
            ],
        ),
        locale="es",
    )
    assert result.output is None
    assert codes(result.errors) == [
        ("a", "formjs.read_as_expression"),
        ("b-c", "formjs.key_invalid"),
    ]
    assert "expresión" in result.errors[0].message


# --- Ida y vuelta ---


def everything():
    conditions = [
        [rule("t", "equals", "x")],
        [rule("t", "is_not_empty")],
        [rule("n", "gt", 1), rule("k", "equals", True)],
        [rule("s", "in", ["a", "b"])],
        [rule("m", "contains", "a")],
        [rule("m", "is_empty")],
        [
            VisibilityRule(
                any_of=[rule("k", "equals", True), rule("m", "contains", "a")]
            )
        ],
    ]
    return Form(
        name="f",
        strict=True,
        content=[
            FieldGroup(
                title="Datos", fields=[TextField(name="g", label="G", required=True)]
            ),
            *[field.model_copy() for field in SOURCES],
            *[
                TextField(name=f"c{i}", label="C", visible_when=rules)
                for i, rules in enumerate(conditions)
            ],
            ObjectListField(
                name="l",
                label="L",
                fields=[
                    TextField(name="p", label="P"),
                    TextField(
                        name="q",
                        label="Q",
                        required=True,
                        visible_when=[rule("p", "equals", "z")],
                    ),
                ],
            ),
        ],
    )


def test_round_trip():
    form = everything()
    first = to_formjs(form)
    assert (first.errors, first.warnings) == ([], [])
    back = from_formjs(first.output)
    assert (back.errors, back.warnings) == ([], [])
    assert to_formjs(back.form).output == first.output
    for before, after in zip(form.fields, back.form.fields):
        assert (type(after), after.name) == (type(before), before.name)
        assert after.visible_when == before.visible_when, before.name


def test_condition_inside_a_list():
    output = to_formjs(everything()).output
    child = output["components"][-1]["components"][1]
    assert child["conditional"] == {"hide": '=this.p != "z"'}
    form = from_formjs(output).form
    good = validate_submission(form, {"g": "1", "l": [{"p": "a"}]})
    bad = validate_submission(form, {"g": "1", "l": [{"p": "z"}]})
    assert good["success"]
    assert [error["field"] for error in bad["errors"]] == ["l[0].q"]


def test_import_keeps_conditions_that_cannot_be_met():
    text = {"type": "textfield", "key": "a", "label": "A"}
    never = '=(a = null or a = "") or (a != null and a != "")'
    other = {**text, "key": "b", "conditional": {"hide": never}}
    form = from_formjs({"type": "default", "components": [text, other]}).form
    for data in ({}, {"a": "x"}):
        assert [field.name for field in form.get_visible_fields(data)] == ["a"]


def test_import_condition_on_a_field_outside_the_list():
    child = {
        "type": "textfield",
        "key": "b",
        "label": "B",
        "conditional": {"hide": "=a = 1"},
    }
    schema = {
        "type": "default",
        "components": [
            {"type": "number", "key": "a", "label": "A"},
            {"type": "dynamiclist", "path": "l", "label": "L", "components": [child]},
        ],
    }
    assert "formjs.condition_in_list" in [
        issue.code for issue in from_formjs(schema).errors
    ]

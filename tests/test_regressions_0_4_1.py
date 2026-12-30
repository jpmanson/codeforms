"""Errores corregidos en la versión 0.4.1."""

import pytest
from pydantic import ValidationError

from codeforms import (
    CheckboxField,
    ContentField,
    DateField,
    EmailField,
    FieldGroup,
    Form,
    FormDataValidator,
    FormStep,
    NumberField,
    ObjectListField,
    SelectField,
    SelectOption,
    TextField,
    VisibilityRule,
    from_formjs,
    validate_form_data,
    validate_form_data_dynamic,
    validate_submission,
)
from codeforms.feel import FeelError, visible_unless

OPTIONS = [SelectOption(value="a", label="A"), SelectOption(value="b", label="B")]


def convert(*components):
    return from_formjs({"id": "F", "components": list(components)})


def codes(result):
    return [issue.code for issue in result.errors]


# --- FormDataValidator ---


def test_create_model_validates_the_readme_example():
    form = Form(
        name="signup",
        content=[
            TextField(name="full_name", label="Name", required=True),
            EmailField(name="email", label="Email", required=True),
            NumberField(name="age", label="Age"),
        ],
    )
    model = FormDataValidator.create_model(form)
    user = model.model_validate({"full_name": "Ada", "email": "ada@example.com"})
    assert (user.full_name, user.age) == ("Ada", None)
    for wrong in ({"full_name": "Ada"}, {"full_name": "Ada", "email": "x"}):
        with pytest.raises(ValidationError):
            model.model_validate(wrong)


@pytest.mark.parametrize("last_is_required", [True, False])
def test_create_model_uses_required_of_each_select(last_is_required):
    form = Form(
        name="f",
        content=[
            SelectField(
                name="s",
                label="S",
                options=OPTIONS,
                multiple=True,
                required=not last_is_required,
            ),
            TextField(name="t", label="T", required=last_is_required),
        ],
    )
    model = FormDataValidator.create_model(form)
    if last_is_required:
        assert model.model_validate({"s": [], "t": "x"}).s == []
    else:
        with pytest.raises(ValidationError):
            model.model_validate({"s": [], "t": "x"})


def test_create_model_skips_static_text():
    form = convert(
        {"type": "text", "text": "Hola"}, {"type": "number", "key": "n"}
    ).form
    assert list(FormDataValidator.create_model(form).model_fields) == ["n"]


# --- Campos y validate_data ---


def test_email_default_value():
    field = EmailField(name="e", label="E", default_value="a@example.com")
    assert field.default_value == "a@example.com"
    with pytest.raises(ValidationError):
        EmailField(name="e", label="E", default_value="no es un email")


@pytest.mark.parametrize(
    "field",
    [
        EmailField(name="x", label="X"),
        NumberField(name="x", label="X"),
        DateField(name="x", label="X"),
        SelectField(name="x", label="X", options=OPTIONS),
        CheckboxField(name="x", label="X"),
    ],
)
def test_validate_data_accepts_missing_optional_fields(field):
    result = Form(name="f", content=[field]).validate_data({})
    assert result["success"] and result["data"] == {"x": None}


@pytest.mark.parametrize("kind", [EmailField, NumberField, DateField])
def test_validate_data_and_blank_values(kind):
    optional = Form(name="f", content=[kind(name="x", label="X")])
    required = Form(name="f", content=[kind(name="x", label="X", required=True)])
    assert optional.validate_data({"x": ""})["success"]
    assert not required.validate_data({"x": ""})["success"]


# --- Formularios estrictos ---


@pytest.mark.parametrize(
    "validate",
    [
        validate_submission,
        validate_form_data,
        validate_form_data_dynamic,
        Form.validate_data,
        Form.validate_all_steps,
    ],
)
def test_every_entry_point_is_strict(validate):
    form = Form(
        name="f",
        strict=True,
        content=[TextField(name="a", label="A", pattern=r"^\d+$")],
    )
    assert validate(form, {"a": "1"})["data"] == {"a": "1"}
    result = validate(form, {"a": "x"})
    assert not result["success"]
    assert [error["field"] for error in result["errors"]] == ["a"]


def test_strict_wizard_steps():
    form = Form(
        name="w",
        strict=True,
        content=[
            FormStep(
                title="1", content=[TextField(name="a", label="A", required=True)]
            ),
            FormStep(
                title="2",
                content=[
                    FieldGroup(
                        title="g",
                        fields=[
                            TextField(
                                name="b",
                                label="B",
                                pattern=r"^\d+$",
                                required=True,
                                visible_when=[VisibilityRule(field="a", value="si")],
                            )
                        ],
                    )
                ],
            ),
            NumberField(name="suelto", label="Suelto", min_value=1),
        ],
    )
    assert form.validate_step(0, {"a": "si"})["data"] == {"a": "si"}
    # La condición del segundo paso depende del primero
    assert not form.validate_step(1, {"a": "si", "b": "x"})["success"]
    assert form.validate_step(1, {"a": "no"})["data"] == {}
    assert not form.validate_step(1, {"a": "no"}, respect_visibility=False)["success"]

    result = form.validate_all_steps({"a": "si", "b": "x", "suelto": "0"})
    assert list(result["step_errors"]) == [1]
    assert [error["field"] for error in result["errors"]] == ["b", "suelto"]
    good = form.validate_all_steps({"a": "si", "b": "1", "suelto": "2"})
    assert good["success"] and good["data"] == {"a": "si", "b": "1", "suelto": 2}


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("9007199254740993", 9007199254740993),
        (" -9007199254740993 ", -9007199254740993),
        (9007199254740993, 9007199254740993),
        ("007", 7),
        ("5.0", 5),
        ("1.5", 1.5),
    ],
)
def test_numbers_keep_their_digits(raw, expected):
    form = Form(name="f", strict=True, content=[NumberField(name="n", label="N")])
    assert validate_submission(form, {"n": raw})["data"] == {"n": expected}


@pytest.mark.parametrize("raw", [True, "1e999", "9" * 5000, 10**400])
def test_numbers_out_of_range_are_errors(raw):
    form = Form(name="f", strict=True, content=[NumberField(name="n", label="N")])
    assert not validate_submission(form, {"n": raw})["success"]


# --- Importación de form-js ---


def make_list(*components):
    return convert({"type": "dynamiclist", "path": "l", "components": list(components)})


def test_static_text_inside_a_list_is_kept():
    group = {
        "type": "group",
        "label": "Detalle",
        "components": [
            {"type": "text", "text": "**Importante**"},
            {"type": "textfield", "key": "a", "validate": {"required": True}},
        ],
    }
    form = make_list(group).form
    items = form.content[0]
    assert isinstance(items, ObjectListField)
    contents = [f.content for f in items.fields if isinstance(f, ContentField)]
    assert contents == ["### Detalle", "**Importante**"]

    html = form.export("html_bootstrap5")["output"]
    assert "<h5>Detalle</h5>" in html and "<strong>Importante</strong>" in html
    assert validate_submission(form, {"l": [{"a": "x"}]})["data"] == {"l": [{"a": "x"}]}
    schema = form.export("json_schema")["output"]["properties"]["l"]["items"]
    assert list(schema["properties"]) == ["a"]


def test_condition_of_a_group_inside_a_list_is_reported():
    group = {
        "type": "group",
        "conditional": {"hide": "=x = 1"},
        "components": [{"type": "textfield", "key": "a"}],
    }
    assert codes(make_list(group)) == ["formjs.condition_in_list"]


def test_texts_without_id_or_with_similar_ids():
    form = convert(
        {"type": "text", "text": "1"},
        {"type": "text", "text": "2"},
        {"type": "text", "id": "a-b", "text": "3"},
        {"type": "text", "id": "a_b", "text": "4"},
    ).form
    assert [f.content for f in form.fields] == ["1", "2", "3", "4"]
    assert len({f.id for f in form.fields}) == 4


@pytest.mark.parametrize(
    "extra",
    [
        {"conditional": "x"},
        {"validate": ["x"]},
        {"properties": "x"},
        {"appearance": 1},
        {"type": ["textfield"]},
        {"type": "select", "values": ["a"]},
        {"type": "select", "values": "a"},
    ],
)
@pytest.mark.parametrize("wrap", [convert, make_list])
def test_malformed_components_are_reported(extra, wrap):
    result = wrap({"type": "textfield", "key": "a", **extra})
    assert result.form is None
    assert "formjs.invalid_value" in codes(result)


def test_deeply_nested_schemas_are_reported():
    component = {"type": "textfield", "key": "a"}
    for _ in range(3000):
        component = {"type": "group", "components": [component]}
    assert "formjs.invalid_value" in codes(convert(component))
    text = '{"components":' + "[" * 200_000 + "]" * 200_000 + "}"
    assert from_formjs(text).form is None


@pytest.mark.parametrize(
    "expression",
    [
        " and ".join(f"(a{i} = 1 or b{i} = 1)" for i in range(30)),
        "(" * 5000 + "a = 1" + ")" * 5000,
        " or ".join(["a = 1"] * 5000),
    ],
)
def test_conditions_too_complex_are_reported(expression):
    with pytest.raises(FeelError, match="too_complex"):
        visible_unless(expression)
    result = convert(
        {"type": "number", "key": "n", "conditional": {"hide": expression}}
    )
    assert codes(result) == ["formjs.condition_invalid"]

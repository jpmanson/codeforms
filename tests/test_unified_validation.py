"""validate_submission como único punto de entrada, opciones dependientes y valores iniciales."""

from datetime import date, datetime

import pytest
from pydantic import ValidationError

from codeforms import (
    CheckboxField,
    CheckboxGroupField,
    DateField,
    DateTimeField,
    DependentOptionsConfig,
    EmailField,
    Form,
    FormDataValidator,
    FormStep,
    HiddenField,
    NumberField,
    ObjectListField,
    RadioField,
    SelectField,
    SelectOption,
    TextareaField,
    TextField,
    ValidationRule,
    VisibilityRule,
    set_locale,
    validate_form_data,
    validate_form_data_dynamic,
    validate_submission,
)


def options(*values):
    return [SelectOption(value=value, label=value.upper()) for value in values]


def strict(*content):
    return Form(name="f", strict=True, content=list(content))


def failed(result):
    return [error["field"] for error in result["errors"]]


COUNTRY = {"name": "pais", "label": "País", "options": options("ar", "uy", "aq")}
CITY = {
    "name": "ciudad",
    "label": "Ciudad",
    "options": options("cba", "mvd"),
    "dependent_options": DependentOptionsConfig(
        depends_on="pais",
        options_map={"ar": options("cba", "ros"), "uy": options("mvd")},
    ),
}


# --- Punto de entrada único ---


@pytest.mark.parametrize("is_strict", [True, False])
def test_results_always_have_the_same_keys(is_strict):
    form = Form(
        name="f",
        strict=is_strict,
        content=[TextField(name="a", label="A", required=True)],
    )
    good = validate_submission(form, {"a": "x"})
    bad = validate_submission(form, {})
    assert set(good) == set(bad) == {"success", "data", "errors", "message"}
    assert (good["data"], good["errors"]) == ({"a": "x"}, [])
    assert (bad["data"], failed(bad)) == (None, ["a"])


def test_common_forms_keep_ignoring_visibility_unless_asked():
    form = Form(
        name="f",
        content=[
            TextField(name="a", label="A"),
            TextField(
                name="b",
                label="B",
                required=True,
                visible_when=[VisibilityRule(field="a", value="si")],
            ),
        ],
    )
    assert failed(validate_submission(form, {"a": "no"})) == ["b"]
    assert validate_submission(form, {"a": "no"}, respect_visibility=True)["success"]
    form.strict = True
    assert validate_submission(form, {"a": "no"})["success"]
    result = validate_submission(form, {"a": "no"}, respect_visibility=False)
    assert failed(result) == ["b"]


@pytest.mark.parametrize("is_strict", [True, False])
def test_one_step(is_strict):
    form = Form(
        name="w",
        strict=is_strict,
        content=[
            FormStep(
                title="1", content=[TextField(name="a", label="A", required=True)]
            ),
            FormStep(
                title="2", content=[TextField(name="b", label="B", required=True)]
            ),
        ],
    )
    assert validate_submission(form, {"a": "x"}, step=0)["data"] == {"a": "x"}
    assert failed(validate_submission(form, {"a": "x"}, step=1)) == ["b"]
    assert not validate_submission(form, {"a": "x"}, step=9)["success"]


def test_old_functions_are_deprecated_and_keep_their_results():
    form = Form(name="f", content=[TextField(name="a", label="A")])
    for validate in (
        validate_form_data,
        validate_form_data_dynamic,
        Form.validate_data,
    ):
        with pytest.warns(DeprecationWarning, match="validate_submission") as caught:
            assert validate(form, {"a": "x"})["data"] == {"a": "x"}
        assert caught[0].filename == __file__


@pytest.mark.filterwarnings("error::DeprecationWarning")
def test_recommended_paths_do_not_warn():
    form = Form(
        name="f",
        content=[FormStep(title="1", content=[TextField(name="a", label="A")])],
    )
    assert form.validate_step(0, {})["success"]
    assert form.validate_all_steps({})["success"]
    assert validate_submission(form, {})["success"]


def test_list_messages_are_translated():
    form = Form(
        name="f",
        content=[
            ObjectListField(
                name="l",
                label="L",
                min_items=2,
                fields=[TextField(name="a", label="A")],
            )
        ],
    )
    set_locale("es")
    try:
        result = validate_submission(form, {"l": [{}]})
    finally:
        set_locale("en")
    assert result["errors"][0]["message"] == "Se esperaban al menos 2 elementos"


# --- Reglas estrictas nuevas ---


@pytest.mark.parametrize(
    "limits, value, is_valid",
    [
        ({"step": 0.1}, "0.3", True),
        ({"step": 0.01}, "1234567.89", True),
        ({"step": 0.01}, "1.005", False),
        ({"step": 1}, "1.5", False),
        ({"step": 2, "min_value": 1}, "5", True),
        ({"step": 2, "min_value": 1}, "4", False),
        ({"step": 1}, "9007199254740993", True),
        ({"step": 0}, "1.5", True),
        ({}, "1.5", True),
    ],
)
def test_step(limits, value, is_valid):
    form = strict(NumberField(name="n", label="N", **limits))
    assert validate_submission(form, {"n": value})["success"] is is_valid


def test_line_breaks_count_once():
    form = strict(
        TextareaField(
            name="t",
            label="T",
            maxlength=5,
            validation_rules=[ValidationRule(type="maxlength", value=5, message="m")],
        )
    )
    assert validate_submission(form, {"t": "ab\r\ncd"})["success"]
    assert not validate_submission(form, {"t": "ab\r\ncde"})["success"]


# --- Opciones dependientes ---


@pytest.mark.parametrize("kind", [SelectField, RadioField])
def test_dependent_options(kind):
    form = strict(SelectField(**COUNTRY), kind(**CITY, required=True))
    ok = {"pais": "ar", "ciudad": "ros"}  # "ros" solo está en options_map
    assert validate_submission(form, ok)["data"] == ok
    assert failed(validate_submission(form, {"pais": "ar", "ciudad": "mvd"})) == [
        "ciudad"
    ]
    assert failed(validate_submission(form, {"pais": "ar"})) == ["ciudad"]
    assert failed(validate_submission(form, {"ciudad": "cba"})) == ["ciudad"]
    # La Antártida no tiene ciudades: no hay nada que completar
    assert validate_submission(form, {"pais": "aq"})["data"] == {"pais": "aq"}


def test_dependent_options_of_several_values():
    form = strict(CheckboxGroupField(**COUNTRY), SelectField(**CITY, multiple=True))
    both = {"pais": ["ar", "uy"], "ciudad": ["cba", "mvd"]}
    assert validate_submission(form, both)["success"]
    assert failed(validate_submission(form, {**both, "pais": ["ar"]})) == ["ciudad"]


def test_dependent_options_of_a_checkbox():
    config = DependentOptionsConfig(
        depends_on="si", options_map={"true": options("a"), "false": options("b")}
    )
    form = strict(
        CheckboxField(name="si", label="Sí"),
        SelectField(name="s", label="S", options=[], dependent_options=config),
    )
    assert validate_submission(form, {"si": "on", "s": "a"})["success"]
    assert validate_submission(form, {"s": "b"})["success"]
    assert not validate_submission(form, {"s": "a"})["success"]


def test_read_only_parent_uses_the_value_of_the_form():
    form = strict(
        SelectField(**COUNTRY, readonly=True, default_value="uy"), SelectField(**CITY)
    )
    assert validate_submission(form, {"ciudad": "mvd"})["success"]
    assert not validate_submission(form, {"pais": "ar", "ciudad": "cba"})["success"]


def test_dependent_options_inside_a_list():
    form = strict(
        ObjectListField(
            name="l", label="L", fields=[SelectField(**COUNTRY), SelectField(**CITY)]
        )
    )
    rows = [{"pais": "ar", "ciudad": "cba"}, {"pais": "uy", "ciudad": "cba"}]
    assert failed(validate_submission(form, {"l": rows})) == ["l[1].ciudad"]


# --- Modelo Pydantic de un formulario estricto ---


def test_strict_model_applies_the_same_rules():
    form = strict(
        TextField(name="codigo", label="C", pattern=r"^\d+$", required=True),
        NumberField(name="n", label="N"),
        DateField(name="d", label="D"),
        TextField(
            name="motivo",
            label="M",
            required=True,
            visible_when=[VisibilityRule(field="codigo", value="1")],
        ),
        ObjectListField(
            name="l", label="L", fields=[TextField(name="a", label="A", required=True)]
        ),
    )
    model = FormDataValidator.create_model(form)
    good = model.model_validate({"codigo": "2", "n": "5", "d": "2026-01-31"})
    assert (good.codigo, good.n, good.d) == ("2", 5, date(2026, 1, 31))
    assert good.motivo is None
    assert model.model_validate_json('{"codigo": "2"}').codigo == "2"

    with pytest.raises(ValidationError) as caught:
        model.model_validate({"codigo": "1", "l": [{"a": "x"}, {}]})
    assert [error["loc"] for error in caught.value.errors()] == [
        ("motivo",),
        ("l", 1, "a"),
    ]
    with pytest.raises(ValidationError):
        model.model_validate({"codigo": "x"})
    assert model.model_json_schema()["required"] == ["codigo"]


def test_strict_model_keeps_braces_in_messages():
    rule = ValidationRule(type="regex", value="^x", message="Usar {formato}")
    form = strict(TextField(name="a", label="A", validation_rules=[rule]))
    with pytest.raises(ValidationError) as caught:
        FormDataValidator.create_model(form).model_validate({"a": "y"})
    assert caught.value.errors()[0]["msg"] == "Usar {formato}"


# --- Valores iniciales ---


def initial_form(is_strict):
    shared = options("x", "y")
    return Form(
        name="f",
        strict=is_strict,
        content=[
            SelectField(name="s", label="S", options=shared),
            RadioField(name="r", label="R", options=shared),
            CheckboxGroupField(name="g", label="G", options=shared),
            CheckboxField(name="k", label="K", checked=True),
            CheckboxField(name="j", label="J"),
            HiddenField(name="h", label=None, value="v"),
            DateTimeField(name="d", label="D"),
        ],
    )


@pytest.mark.parametrize(
    "output_format", ["html", "html_bootstrap4", "html_bootstrap5"]
)
@pytest.mark.parametrize("is_strict", [True, False])
def test_initial_values_are_shown(is_strict, output_format):
    form = initial_form(is_strict).set_default_values(
        {
            "s": "y",
            "r": "x",
            "g": ["x", "y"],
            "k": False,
            "j": True,
            "h": 7,
            "d": datetime(2026, 1, 31, 10, 30),
        }
    )
    assert [o.selected for o in form.fields[0].options] == [False, True]
    assert [o.selected for o in form.fields[1].options] == [True, False]
    html = form.export(output_format)["output"]
    assert html.count("checked=") == 4  # r=x, g=x, g=y, j
    assert html.count(" selected") == 1
    assert 'value="7"' in html and 'value="2026-01-31T10:30:00"' in html
    assert 'value="on"' in html and 'value="True"' not in html


def test_default_value_selects_an_option_without_set_default_values():
    field = SelectField(
        name="s", label="S", options=options("x", "y"), default_value="y"
    )
    html = Form(name="f", content=[field]).export("html")["output"]
    assert '<option value="y" selected="selected">' in html


def test_missing_values_when_setting_initial_ones():
    def build(is_strict):
        chosen = [SelectOption(value="x", label="X", selected=True)]
        return Form(
            name="f",
            strict=is_strict,
            content=[SelectField(name="s", label="S", options=chosen)],
        )

    def is_selected(form):
        return form.fields[0].options[0].selected

    assert is_selected(build(False).set_default_values({}))  # como siempre
    assert not is_selected(build(False).set_default_values({"s": None}))
    assert not is_selected(build(True).set_default_values({}))


def test_saved_data_can_be_edited_and_sent_again():
    form = strict(
        SelectField(**COUNTRY),
        SelectField(**CITY),
        ObjectListField(name="l", label="L", fields=[DateField(name="d", label="D")]),
        EmailField(name="e", label="E"),
    )
    data = {"pais": "uy", "ciudad": "mvd", "l": [{"d": date(2026, 1, 31)}]}
    html = form.set_default_values(data).export("html")["output"]
    assert '<option value="mvd" selected>' in html
    assert "2026-01-31" in html

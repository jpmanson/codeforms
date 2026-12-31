"""Comparación de un campo con otro (``compare_with``)."""

import json
from datetime import date

import pytest
from pydantic import ValidationError

from codeforms import (
    DateField,
    DateTimeField,
    EmailField,
    FieldComparison,
    Form,
    NumberField,
    ObjectListField,
    TextField,
    TimeField,
    VisibilityRule,
    from_formjs,
    get_messages,
    set_locale,
    to_formjs,
    validate_submission,
)
from tests.test_strict_browser import run_in_browser


def pair(kind, operator, first=None, **extra):
    """``b`` se compara con ``a``."""
    rule = FieldComparison(field="a", operator=operator)
    return Form(
        name="f",
        strict=True,
        content=[
            kind(name="a", label="A", **(first or {})),
            kind(name="b", label="B", compare_with=[rule], **extra),
        ],
    )


def messages(form, **data):
    return [
        (e["field"], e["message"]) for e in validate_submission(form, data)["errors"]
    ]


@pytest.mark.parametrize(
    "kind, low, high",
    [
        (NumberField, "9", "10"),  # como texto, "10" es menor que "9"
        (DateField, "2027-01-05", "2027-01-08"),
        (DateTimeField, "2027-01-05T09:00", "2027-01-05T10:00"),
        (TimeField, "09:00", "09:00:30"),
    ],
)
def test_ordering(kind, low, high):
    expected = {
        "gt": (True, False, False),
        "gte": (True, True, False),
        "lt": (False, False, True),
        "lte": (False, True, True),
        "equals": (False, True, False),
        "not_equals": (True, False, True),
    }
    for operator, results in expected.items():
        form = pair(kind, operator)
        cases = [(low, high), (low, low), (high, low)]
        assert tuple(not messages(form, a=a, b=b) for a, b in cases) == results


def test_same_time_with_and_without_seconds():
    assert messages(pair(TimeField, "gte"), a="10:00:00", b="10:00") == []


def test_a_time_zone_does_not_skip_the_comparison():
    form = pair(DateTimeField, "gte")
    assert messages(form, a="2027-01-05T10:00", b="2020-01-05T10:00+00:00")


def test_messages_name_the_other_field():
    data = {"a": "2027-01-05", "b": "2027-01-01"}
    assert messages(pair(DateField, "gte"), **data) == [("b", "Cannot be before “A”")]
    set_locale("es")
    try:
        assert messages(pair(DateField, "gte"), **data) == [
            ("b", "No puede ser anterior a «A»")
        ]
    finally:
        set_locale("en")
    form = pair(DateField, "gte")
    form.fields[1].compare_with[0].message = "Own"
    assert messages(form, **data) == [("b", "Own")]


@pytest.mark.parametrize("data", [{"a": "5"}, {"b": "1"}, {}, {"a": "", "b": "1"}])
def test_nothing_to_compare(data):
    assert messages(pair(NumberField, "gte"), **data) == []


def test_an_invalid_value_has_only_its_own_error():
    form = pair(DateField, "gte")
    assert [name for name, _ in messages(form, a="x", b="2027-01-01")] == ["a"]
    assert [name for name, _ in messages(form, a="2027-01-01", b="x")] == ["b"]


def test_a_hidden_field_is_not_compared():
    form = pair(
        NumberField, "gte", {"visible_when": [VisibilityRule(field="b", value=0)]}
    )
    assert messages(form, a="5", b="1") == []


def test_a_readonly_field_is_compared_with_what_it_shows():
    first = {"readonly": True, "default_value": date(2027, 1, 5)}
    form = pair(DateField, "gte", first)
    assert messages(form, a="2000-01-01", b="2027-01-01")
    assert messages(form, a="2099-01-01", b="2027-01-05") == []
    empty = pair(TextField, "equals", {"readonly": True})
    assert messages(empty, b="x") == []


def test_text_can_be_confirmed():
    form = pair(EmailField, "equals")
    assert messages(form, a="x@y.co", b="x@y.co") == []
    assert messages(form, a="x@y.co", b="z@y.co") == [("b", "Must be the same as “A”")]


def test_rows_are_compared_on_their_own():
    row = pair(NumberField, "gte").content
    form = Form(
        name="f",
        strict=True,
        content=[ObjectListField(name="l", label="L", fields=row)],
    )
    rows = [{"a": 1, "b": 2}, {"a": 3, "b": 2}]
    assert [name for name, _ in messages(form, l=rows)] == ["l[1].b"]


@pytest.mark.parametrize(
    "target, kind", [("x", DateField), ("b", DateField), ("a", TextField)]
)
def test_a_wrong_comparison_cannot_be_created(target, kind):
    rule = FieldComparison(field=target, operator="gte")
    content = [
        kind(name="a", label="A"),
        DateField(name="b", label="B", compare_with=[rule]),
    ]
    with pytest.raises(ValidationError):
        Form(name="f", content=content)
    with pytest.raises(ValidationError):
        ObjectListField(name="l", label="L", fields=content)


def test_texts_have_no_order():
    with pytest.raises(ValidationError):
        pair(TextField, "gte")


def test_common_forms_do_not_check_it():
    form = pair(NumberField, "gte")
    form.strict = False
    assert validate_submission(form, {"a": 5, "b": 1})["success"]


def test_json_roundtrip():
    form = pair(DateField, "gte")
    assert Form.loads(json.dumps(form.to_dict())) == form


def test_every_message_exists_in_both_languages():
    keys = [{k for k in get_messages(x) if "compar" in k} for x in ("en", "es")]
    assert keys[0] == keys[1] and len(keys[0]) == 13


# --- form-js ---


def schema(value, message=None, **first):
    properties = {"compare_with": value, "data_flags": "1"}
    if message:
        properties["compare_message"] = message
    return {
        "id": "f",
        "components": [
            {"type": "datetime", "subtype": "date", "key": "desde", **first},
            {
                "type": "datetime",
                "subtype": "date",
                "key": "hasta",
                "properties": properties,
            },
        ],
    }


def test_import_and_export():
    form = from_formjs(schema(">= desde", "Al revés")).form
    field = form.fields[1]
    assert field.compare_with == [
        FieldComparison(field="desde", operator="gte", message="Al revés")
    ]
    assert field.attributes == {"data_flags": "1"}
    exported = to_formjs(form).output
    assert exported["components"][1]["properties"] == {
        "data_flags": "1",
        "compare_with": ">= desde",
        "compare_message": "Al revés",
    }


def test_several_comparisons():
    form = from_formjs(schema(">desde, != desde")).form
    rules = form.fields[1].compare_with
    assert [rule.operator for rule in rules] == ["gt", "not_equals"]
    result = to_formjs(form)
    assert result.warnings == []
    assert (
        result.output["components"][1]["properties"]["compare_with"]
        == "> desde, != desde"
    )
    rules[0].message = "x"
    assert [w.code for w in to_formjs(form).warnings] == ["formjs.not_checked"]


@pytest.mark.parametrize(
    "value, first, code",
    [
        ("desde", {}, "formjs.comparison_invalid"),
        (">= 2027-01-01", {}, "formjs.comparison_invalid"),
        (">= desde,", {}, "formjs.comparison_invalid"),
        (">= otro", {}, "formjs.invalid_value"),
        (">= desde", {"subtype": "time"}, "formjs.invalid_value"),
    ],
)
def test_a_wrong_property_is_reported(value, first, code):
    top = schema(value, **first)
    in_list = {
        "id": "f",
        "components": [
            {"type": "dynamiclist", "path": "l", "components": top["components"]}
        ],
    }
    for source in (top, in_list):
        result = from_formjs(source, locale="es")
        assert result.form is None
        assert [(e.key, e.code) for e in result.errors] == [("hasta", code)]


# --- Navegador ---

SCRIPT = """
addEventListener("load", function () {
  var form = document.getElementById("f"), out = {};
  function by(name) { return form.querySelector('[name="' + name + '"]'); }
  function set(name, value) {
    by(name).value = value;
    by(name).dispatchEvent(new Event("change", {bubbles: true}));
  }
  function errors() {
    return Array.from(form.querySelectorAll(".cf-error")).filter(function (el) { return !el.hidden; })
      .map(function (el) { return el.closest("[data-cf-field]").dataset.cfField + ": " + el.textContent; });
  }
  function check(values) {
    Object.keys(values).forEach(function (name) { set(name, values[name]); });
    window.codeformsValidate.f();
    return errors();
  }
  try {
    out.empty = check({desde: "2027-01-05"});
    out.before = check({hasta: "2027-01-01"});
    set("desde", "2027-01-01");
    out.corrected = errors();
    out.numbers = check({n: "9", m: "10"});
    out.less = check({m: "8"});
    out.times = check({m: "", h: "10:00:00", k: "10:00"});
    form.querySelector("[data-cf-add]").click();
    var row = document.querySelector("[data-cf-row]");
    row.querySelector('[data-cf-sub="a"]').value = "3";
    row.querySelector('[data-cf-sub="b"]').value = "2";
    out.row = check({});
  } catch (error) { out.error = String(error.stack); }
  var result = document.createElement("pre");
  result.id = "result";
  result.textContent = JSON.stringify(out);
  document.body.append(result);
});
"""


def test_browser(tmp_path):
    def after(name, operator="gte"):
        return {"compare_with": [FieldComparison(field=name, operator=operator)]}

    form = Form(
        name="f",
        strict=True,
        content=[
            DateField(name="desde", label="Desde"),
            DateField(name="hasta", label="Hasta", **after("desde")),
            NumberField(name="n", label="N"),
            NumberField(name="m", label="M", **after("n", "gt")),
            TimeField(name="h", label="H", attributes={"step": "1"}),
            TimeField(name="k", label="K", attributes={"step": "1"}, **after("h")),
            ObjectListField(
                name="l", label="L", fields=pair(NumberField, "gte").content
            ),
        ],
    )
    assert run_in_browser(form, SCRIPT, tmp_path) == {
        "empty": [],
        "before": ["hasta: Cannot be before “Desde”"],
        "corrected": [],
        "numbers": [],
        "less": ["m: Must be greater than “N”"],
        "times": [],
        "row": ["l: 1: Must be greater than or equal to “A”"],
    }

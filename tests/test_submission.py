"""Formularios estrictos: validación de lo enviado, condiciones y HTML."""

import json

import pytest

from codeforms import (
    Form,
    TextField,
    evaluate_visibility,
    from_formjs,
    validate_submission,
)
from codeforms.feel import FeelError, visible_unless


def make(*components):
    result = from_formjs({"id": "F", "components": list(components)})
    assert not result.errors, result.errors
    return result.form


def submit(form, **data):
    return validate_submission(form, data)


def failed(result):
    return [error["field"] for error in result["errors"]]


def test_common_forms_are_validated_as_before():
    form = Form(
        name="f", content=[TextField(name="a", label="A", pattern="^x", minlength=2)]
    )
    assert submit(form, a="yy")["success"]  # el patrón nunca se controló acá
    assert not submit(form, a="y")["success"]


def test_values_are_returned_with_their_type():
    form = make(
        {"type": "number", "key": "n"},
        {"type": "number", "key": "d"},
        {"type": "checkbox", "key": "si"},
        {"type": "checkbox", "key": "no"},
        {"type": "checklist", "key": "c", "values": [{"value": "a"}, {"value": "b"}]},
        {"type": "textfield", "key": "vacio"},
        {"type": "number", "key": "sin_numero"},
    )
    result = submit(form, n="5", d="2.5", si="on", c="a", vacio=" ", sin_numero="")
    assert result["data"] == {"n": 5, "d": 2.5, "si": True, "no": False, "c": ["a"]}
    assert isinstance(result["data"]["n"], int)


@pytest.mark.parametrize(
    "component, value",
    [
        ({"type": "textfield", "validate": {"required": True}}, "  "),
        ({"type": "checkbox", "validate": {"required": True}}, None),
        ({"type": "textfield", "validate": {"minLength": 3}}, "ab"),
        ({"type": "textarea", "validate": {"maxLength": 3}}, "abcd"),
        ({"type": "textfield", "validate": {"pattern": "^[0-9]+$"}}, "12a"),
        ({"type": "textfield", "validate": {"validationType": "email"}}, "a@b"),
        ({"type": "textfield", "validate": {"validationType": "phone"}}, "4530"),
        ({"type": "textfield", "properties": {"type": "url"}}, "javascript:alert(1)"),
        ({"type": "number", "validate": {"min": 1}}, "0"),
        ({"type": "number"}, "nan"),
        ({"type": "number"}, "doce"),
        ({"type": "datetime"}, "31/12/2026"),
        ({"type": "datetime", "subtype": "time"}, "25:00"),
        ({"type": "datetime", "subtype": "datetime"}, "ayer"),
        ({"type": "select", "values": [{"value": "a"}]}, "z"),
        ({"type": "taglist", "values": [{"value": "a"}]}, ["a", "z"]),
        ({"type": "textfield"}, ["a", "b"]),
    ],
)
def test_invalid_values_are_rejected(component, value):
    assert failed(submit(make({"key": "x", **component}), x=value)) == ["x"]


def test_hidden_fields_are_neither_required_nor_stored():
    form = make(
        {"type": "radio", "key": "tipo", "values": [{"value": "a"}, {"value": "b"}]},
        {
            "type": "textfield",
            "key": "motivo",
            "validate": {"required": True},
            "conditional": {"hide": '=tipo != "b"'},
        },
        {
            "type": "textfield",
            "key": "detalle",
            "conditional": {"hide": "=motivo = null"},
        },
    )
    assert submit(form, tipo="a", motivo="x", detalle="y")["data"] == {"tipo": "a"}
    assert failed(submit(form, tipo="b")) == ["motivo"]
    assert submit(form, tipo="b", motivo="x", detalle="y")["data"] == {
        "tipo": "b",
        "motivo": "x",
        "detalle": "y",
    }


def test_read_only_values_are_not_trusted():
    form = make(
        {
            "type": "number",
            "key": "monto",
            "readonly": True,
            "validate": {"required": True},
        }
    )
    assert submit(form, monto="999")["data"] == {}


def test_object_lists_are_validated_row_by_row():
    form = make(
        {
            "type": "dynamiclist",
            "path": "items",
            "validate": {"required": True},
            "components": [
                {"type": "textfield", "key": "p", "validate": {"required": True}},
                {"type": "number", "key": "n", "validate": {"min": 1}},
            ],
        }
    )
    good = [{"p": "a", "n": 2}, {"p": "b"}]
    assert submit(form, items=json.dumps(good))["data"] == {"items": good}
    assert submit(form, items=good)["data"] == {"items": good}
    assert failed(submit(form, items='[{"p": "a"}, {"n": 0}]')) == [
        "items[1].p",
        "items[1].n",
    ]
    assert failed(submit(form, items="[]")) == ["items"]
    assert failed(submit(form, items="[1]")) == ["items"]
    assert failed(submit(form, items="[mal")) == ["items"]
    assert submit(form, items=[{"p": "a", "otro": 1}])["data"] == {
        "items": [{"p": "a"}]
    }


@pytest.mark.parametrize(
    "hide, data, visible",
    [
        ('=a = "x"', {"a": "x"}, False),
        ('=a = "x"', {}, True),
        ("=a > 5", {"a": 6}, False),
        ("=a > 5", {}, True),
        ("=5 < a", {"a": 6}, False),
        ("=not(a > 5)", {"a": 6}, True),
        ("=not(a > 5)", {}, True),
        ("=not(a > 5)", {"a": 5}, False),
        ("=a", {"a": True}, False),
        ("=not(a)", {"a": False}, False),
        ("=a = null", {}, False),
        ('=a = "x" or b = 1', {"a": "y", "b": 1}, False),
        ('=a = "x" and b = 1', {"a": "y", "b": 1}, True),
        ('=(a = "x" or a = "y") and not(b)', {"a": "y", "b": False}, False),
        ('=a in ("x", "y")', {"a": "y"}, False),
        ('=list contains(a, "x")', {"a": ["x", "z"]}, False),
        ('=not(list contains(a, "x"))', {"a": ["z"]}, False),
    ],
)
def test_conditions(hide, data, visible):
    field = TextField(name="t", label="T", visible_when=visible_unless(hide))
    assert evaluate_visibility(field, data) is visible


@pytest.mark.parametrize(
    "hide",
    ["=", "=a =", "=a = b", "=(a", "=a > true", "=a.b = 1", "=a + 1", '="x"', "=a b"],
)
def test_conditions_that_cannot_be_translated(hide):
    with pytest.raises(FeelError):
        visible_unless(hide)


def test_html_and_script_escape_their_data():
    form = make(
        {
            "type": "text",
            "id": "t",
            "text": "<script>x</script> **ok** [a](javascript:x)",
        },
        {"type": "textfield", "key": "a", "label": "</script><b>"},
        {
            "type": "dynamiclist",
            "path": "l",
            "components": [{"type": "textfield", "key": "s"}],
        },
    )
    result = form.export(output_format="html_bootstrap4", id="f")
    html, script = result["output"], result["javascript_validation_code"]
    assert "<script>x" not in html and "<b>" not in html and "href" not in html
    assert "<strong>ok</strong>" in html
    assert script.count("</script>") == 1
    assert 'data-cf-sub="s"' in html and 'name="s"' not in html


@pytest.mark.parametrize(
    "output_format", ["html", "html_bootstrap4", "html_bootstrap5"]
)
def test_select_does_not_choose_for_the_user(output_format):
    form = make({"type": "select", "key": "a", "values": [{"value": "x"}]})
    assert (
        '<option value="" selected>'
        in form.export(output_format=output_format)["output"]
    )


def test_json_schema_skips_static_text():
    form = make(
        {"type": "text", "id": "t", "text": "x"},
        {"type": "datetime", "subtype": "time", "key": "h"},
    )
    properties = form.export(output_format="json_schema")["output"]["properties"]
    assert properties == {"h": {"type": "string", "format": "time", "title": "h"}}


def test_loading_does_not_change_the_source():
    source = make({"type": "textfield", "key": "a"}).to_dict()
    copy = json.loads(json.dumps(source))
    Form.loads(source)
    assert source == copy

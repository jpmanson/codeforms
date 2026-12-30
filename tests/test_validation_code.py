from __future__ import annotations

import json
import re

import pytest

from codeforms import Form
from codeforms.export import js_identifier, js_validation_rules
from codeforms.fields import (
    HiddenField,
    NumberField,
    TextareaField,
    TextField,
    ValidationRule,
)


def _js(
    form: Form, output_format: str = "html_bootstrap4", form_id: str = "form1"
) -> str:
    return form.export(output_format=output_format, id=form_id)[
        "javascript_validation_code"
    ]


def _rules_json(js: str) -> list:
    """Extrae el array RULES embebido en el script generado."""
    match = re.search(r"var RULES = (\[.*?\]);", js, re.DOTALL)
    assert match, "no se encontro el array RULES en el script"
    return json.loads(match.group(1))


def _simple_form(**field_kwargs) -> Form:
    return Form(
        name="approve_form",
        title="Aprobacion",
        content=[TextField(name="comentario", label="Comentario", **field_kwargs)],
    )


@pytest.mark.parametrize(
    "output_format", ["html", "html_bootstrap4", "html_bootstrap5"]
)
def test_validation_code_is_generated_for_every_html_format(output_format):
    """Bootstrap 4/5 no recibia ningun codigo de validacion."""
    js = _js(_simple_form(required=True), output_format)

    assert js
    assert "function validate(form)" in js


def test_no_validation_code_when_there_is_nothing_to_validate():
    js = _js(_simple_form())

    assert js == ""


def test_hidden_fields_alone_produce_no_validation_code():
    form = Form(
        name="f",
        title="t",
        content=[HiddenField(name="_action", value="approve", label=None)],
    )

    assert _js(form) == ""


def test_script_targets_the_exported_form_id_not_the_form_name():
    """El selector usaba form.name, que no es lo que va en el atributo id."""
    js = _js(_simple_form(required=True), form_id="123_approve")

    assert 'var FORM_ID = "123_approve"' in js
    assert 'getElementById("approve_form")' not in js


def test_field_name_that_is_not_a_js_identifier_does_not_break_the_script():
    """`let mi-campo = ...` era un SyntaxError."""
    form = Form(
        name="f",
        title="t",
        content=[TextareaField(name="mi-campo", label="Comentario", required=True)],
    )
    js = _js(form)

    assert "let mi-campo" not in js
    assert [r["name"] for r in _rules_json(js)] == ["mi-campo"]


def test_field_name_that_is_a_js_reserved_word_does_not_break_the_script():
    form = Form(
        name="f",
        title="t",
        content=[TextField(name="class", label="Clase", required=True)],
    )
    js = _js(form)

    assert "let class" not in js
    assert [r["name"] for r in _rules_json(js)] == ["class"]


def test_messages_with_quotes_are_escaped():
    """Un apostrofe en el mensaje rompia el string del JS generado."""
    form = Form(
        name="f",
        title="t",
        content=[
            TextField(
                name="n",
                label="Comentario d'obra",
                validation_rules=[
                    ValidationRule(
                        type="minlength", value=3, message="Muy corto: usa 'mas' texto"
                    )
                ],
            )
        ],
    )
    js = _js(form)
    rules = _rules_json(js)

    assert rules[0]["checks"][0]["message"] == "Muy corto: usa 'mas' texto"
    assert "d'obra" in rules[0]["requiredMessage"]


def test_regex_rule_with_backslashes_survives_serialization():
    form = Form(
        name="f",
        title="t",
        content=[
            TextField(
                name="n",
                label="N",
                validation_rules=[
                    ValidationRule(
                        type="regex", value=r"^\d{3}-\d{2}$", message="Formato"
                    )
                ],
            )
        ],
    )
    rules = _rules_json(_js(form))

    assert rules[0]["checks"][0]["value"] == r"^\d{3}-\d{2}$"


def test_all_supported_rule_types_are_emitted():
    form = Form(
        name="f",
        title="t",
        content=[
            NumberField(
                name="monto",
                label="Monto",
                validation_rules=[
                    ValidationRule(type="min", value=1, message="min"),
                    ValidationRule(type="max", value=10, message="max"),
                    ValidationRule(type="minlength", value=1, message="minlen"),
                    ValidationRule(type="maxlength", value=5, message="maxlen"),
                    ValidationRule(type="regex", value="^[0-9]+$", message="re"),
                ],
            )
        ],
    )
    checks = _rules_json(_js(form))[0]["checks"]

    assert [c["type"] for c in checks] == [
        "min",
        "max",
        "minlength",
        "maxlength",
        "regex",
    ]


def test_unknown_rule_types_are_skipped():
    form = Form(
        name="f",
        title="t",
        content=[
            TextField(
                name="n",
                label="N",
                required=True,
                validation_rules=[
                    ValidationRule(type="algo_inventado", value=1, message="x")
                ],
            )
        ],
    )
    checks = _rules_json(_js(form))[0]["checks"]

    assert checks == []


def test_script_uses_addeventlistener_not_onsubmit_assignment():
    """La asignacion a onsubmit pisaba cualquier otro handler del form."""
    js = _js(_simple_form(required=True))

    assert 'addEventListener("submit"' in js
    assert ".onsubmit =" not in js


def test_script_is_guarded_against_a_missing_form_element():
    js = _js(_simple_form(required=True))

    assert "if (!form) return;" in js


def test_backwards_compatible_alias_is_exposed():
    js = _js(_simple_form(required=True))

    assert "window.validate_approve_form = function (form)" in js


def test_alias_is_omitted_when_the_form_name_cannot_be_an_identifier():
    form = Form(
        name="approve form",
        title="t",
        content=[TextField(name="n", label="N", required=True)],
    )
    js = _js(form)

    assert "window.validate_approve form" not in js
    assert "window.codeformsValidate" in js


class TestJsIdentifier:
    def test_valid_name_passes_through(self):
        assert js_identifier("approve_form") == "approve_form"

    def test_invalid_characters_are_replaced(self):
        assert js_identifier("approve form") == "approve_form"
        assert js_identifier("mi-campo") == "mi_campo"

    def test_name_starting_with_a_digit_is_rejected(self):
        assert js_identifier("1form") is None

    def test_reserved_word_is_rejected(self):
        assert js_identifier("class") is None

    def test_empty_name_is_rejected(self):
        assert js_identifier("") is None
        assert js_identifier(None) is None


class TestJsValidationRules:
    def test_fields_without_rules_or_required_are_omitted(self):
        form = Form(
            name="f",
            title="t",
            content=[
                TextField(name="a", label="A"),
                TextField(name="b", label="B", required=True),
            ],
        )

        assert [r["name"] for r in js_validation_rules(form)] == ["b"]

    def test_required_flag_is_carried_over(self):
        form = Form(
            name="f",
            title="t",
            content=[TextField(name="a", label="A", required=True)],
        )
        rule = js_validation_rules(form)[0]

        assert rule["required"] is True
        assert rule["requiredMessage"]

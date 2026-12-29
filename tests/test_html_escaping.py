from __future__ import annotations

import pytest

from codeforms import Form
from codeforms.export import attrs_to_str, html_attr, html_text
from codeforms.fields import (
    CheckboxGroupField,
    FieldGroup,
    RadioField,
    SelectField,
    SelectOption,
    TextareaField,
    TextField,
)

XSS = '<script>alert("x")</script>'


def _html(*content, output_format: str = "html_bootstrap4") -> str:
    form = Form(name="f", title="T", content=list(content))
    return form.export(output_format=output_format, id="form1")["output"]


def test_field_label_is_escaped():
    html = _html(TextField(name="n", label=XSS))

    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_help_text_is_escaped():
    html = _html(TextField(name="n", label="N", help_text=XSS))

    assert "<script>" not in html


def test_default_value_cannot_break_out_of_the_attribute():
    html = _html(TextField(name="n", label="N", default_value='" onfocus="alert(1)'))

    assert 'onfocus="alert(1)"' not in html
    assert "&quot;" in html


def test_placeholder_cannot_break_out_of_the_attribute():
    html = _html(TextField(name="n", label="N", placeholder='" autofocus x="'))

    # El texto sigue ahi, pero neutralizado dentro del valor del atributo:
    # nunca como un atributo autofocus propio del input.
    assert 'placeholder="&quot; autofocus x=&quot;"' in html


def test_select_option_label_and_value_are_escaped():
    html = _html(
        SelectField(
            name="s",
            label="S",
            options=[SelectOption(value='a"b', label=XSS)],
        )
    )

    assert "<script>" not in html
    assert "&quot;" in html


def test_radio_option_label_is_escaped():
    html = _html(
        RadioField(name="r", label="R", options=[SelectOption(value="a", label=XSS)])
    )

    assert "<script>" not in html


def test_checkbox_group_option_label_is_escaped():
    html = _html(
        CheckboxGroupField(
            name="c", label="C", options=[SelectOption(value="a", label=XSS)]
        )
    )

    assert "<script>" not in html


def test_textarea_content_is_escaped():
    html = _html(TextareaField(name="t", label="T", default_value=XSS))

    assert "<script>" not in html


def test_group_title_and_description_are_escaped():
    html = _html(
        FieldGroup(
            title=XSS,
            description=XSS,
            fields=[TextField(name="n", label="N")],
        )
    )

    assert "<script>" not in html


def test_custom_attributes_are_escaped():
    html = _html(
        TextField(name="n", label="N", attributes={"data-x": '" onclick="alert(1)'})
    )

    assert 'onclick="alert(1)"' not in html


def test_custom_attribute_name_cannot_inject_extra_attributes():
    html = _html(TextField(name="n", label="N", attributes={'x" onclick="a': "1"}))

    # Los caracteres invalidos se descartan, dejando un unico atributo inerte
    # en lugar de cerrar el valor y abrir un handler.
    assert 'xonclicka="1"' in html
    assert 'onclick="a"' not in html


def test_escaping_does_not_alter_plain_text():
    html = _html(TextField(name="n", label="Razon social", help_text="Sin IVA"))

    assert ">Razon social</label>" in html
    assert ">Sin IVA</small>" in html


class TestHelpers:
    def test_html_text_escapes_markup_but_not_quotes(self):
        assert html_text('<a> & "x"') == '&lt;a&gt; &amp; "x"'

    def test_html_attr_escapes_quotes(self):
        assert html_attr('a"b') == "a&quot;b"

    @pytest.mark.parametrize("value", [None, ""])
    def test_helpers_handle_empty_values(self, value):
        assert html_text(value) == ""
        assert html_attr(value) == ""

    def test_attrs_to_str_skips_empty_values(self):
        assert attrs_to_str({"a": "1", "b": "", "c": None}) == 'a="1"'

    def test_attrs_to_str_escapes_values(self):
        assert attrs_to_str({"a": 'x"y'}) == 'a="x&quot;y"'

    def test_attrs_to_str_filters_attribute_names(self):
        assert attrs_to_str({'a" onclick="x': "1"}) == 'aonclickx="1"'


def test_action_and_attributes_of_the_form_are_exported():
    form = Form(
        name="f",
        content=[],
        css_classes="a",
        action='/x"><script>',
        attributes={"method": "post", "class": "b", "id": "otro", "data-x": '"'},
    )
    tag = form.export("html", id="mio")["output"].split(">")[0]
    assert 'id="mio"' in tag and "otro" not in tag
    assert 'class="a b"' in tag and 'method="post"' in tag
    assert "&quot;&gt;&lt;script" in tag and "data-x" in tag


def test_enctype_of_the_form():
    form = Form(name="f", content=[], attributes={"enctype": "text/plain"})
    assert 'enctype="text/plain"' in form.export("html")["output"]
    html = form.export("html", enctype="multipart/form-data")["output"]
    assert 'enctype="multipart/form-data"' in html

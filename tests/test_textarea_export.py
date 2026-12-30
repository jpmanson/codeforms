from __future__ import annotations

import pytest

from codeforms import Form
from codeforms.fields import TextareaField


def _export(field: TextareaField, output_format: str = "html_bootstrap4") -> str:
    form = Form(name="comment_form", title="Comentario", content=[field])
    return form.export(output_format=output_format, id="form1")["output"]


@pytest.mark.parametrize(
    "output_format", ["html", "html_bootstrap4", "html_bootstrap5"]
)
def test_textarea_renders_as_textarea_tag(output_format):
    """Un textarea debe emitirse como <textarea>, nunca como <input>."""
    html = _export(TextareaField(name="comentario", label="Comentario"), output_format)

    assert "<textarea " in html
    assert "</textarea>" in html
    # El bug original: <input type="textarea"> el navegador lo degrada a
    # type="text", quedando un campo de una sola linea.
    assert 'type="textarea"' not in html


def test_textarea_keeps_name_and_id():
    field = TextareaField(name="comentario", label="Comentario")
    html = _export(field)

    assert 'name="comentario"' in html
    assert f'id="{field.id}"' in html


def test_textarea_emits_size_and_length_attributes():
    html = _export(
        TextareaField(
            name="comentario",
            label="Comentario",
            rows=8,
            cols=40,
            minlength=10,
            maxlength=500,
        )
    )

    assert 'rows="8"' in html
    assert 'cols="40"' in html
    assert 'minlength="10"' in html
    assert 'maxlength="500"' in html


def test_textarea_default_rows_is_emitted():
    """rows tiene default 3 en el modelo y debe llegar al HTML."""
    html = _export(TextareaField(name="comentario", label="Comentario"))

    assert 'rows="3"' in html


def test_textarea_required_and_readonly():
    html = _export(
        TextareaField(
            name="comentario", label="Comentario", required=True, readonly=True
        )
    )

    assert 'required="required"' in html
    assert 'readonly="readonly"' in html


def test_textarea_value_goes_in_content_not_attribute():
    html = _export(
        TextareaField(
            name="comentario", label="Comentario", default_value="Primera linea"
        )
    )

    assert ">Primera linea</textarea>" in html
    assert 'value="Primera linea"' not in html


def test_textarea_content_is_escaped():
    """Un valor con markup no debe poder cerrar el textarea."""
    html = _export(
        TextareaField(
            name="comentario",
            label="Comentario",
            default_value="</textarea><script>alert(1)</script>",
        )
    )

    assert "<script>" not in html
    assert html.count("</textarea>") == 1


def test_textarea_placeholder_and_custom_attributes():
    html = _export(
        TextareaField(
            name="comentario",
            label="Comentario",
            placeholder="Escribi un comentario",
            attributes={"data-test": "comentario"},
        )
    )

    assert 'placeholder="Escribi un comentario"' in html
    assert 'data-test="comentario"' in html


def test_textarea_gets_bootstrap_class():
    html = _export(TextareaField(name="comentario", label="Comentario"))

    assert 'class="form-control"' in html


def test_textarea_has_label_bound_to_field():
    field = TextareaField(name="comentario", label="Comentario")
    html = _export(field)

    assert f'for="{field.id}"' in html
    assert ">Comentario</label>" in html


def test_readonly_input_emits_readonly():
    from codeforms.fields import TextField

    form = Form(
        name="f",
        title="t",
        content=[TextField(name="codigo", label="Codigo", readonly=True)],
    )
    html = form.export(output_format="html_bootstrap4", id="form1")["output"]

    assert 'readonly="readonly"' in html


def test_hidden_field_has_no_wrapper_or_presentation_classes():
    """Los hidden no deben ocupar espacio ni arrastrar clases de presentacion."""
    from codeforms.fields import HiddenField

    form = Form(
        name="f",
        title="t",
        content=[HiddenField(name="_action", value="approve", label=None)],
    )
    html = form.export(output_format="html_bootstrap4", id="form1")["output"]

    assert 'name="_action"' in html
    assert 'value="approve"' in html
    assert 'type="hidden"' in html
    assert "form-group" not in html
    assert "form-control" not in html
    assert "<label" not in html

"""Vista de solo lectura de los datos cargados."""

import io
import re
from datetime import date, datetime
from decimal import Decimal
from html.parser import HTMLParser

import pytest

from codeforms import (
    CheckboxField,
    CheckboxGroupField,
    ContentField,
    DateField,
    DateTimeField,
    DependentOptionsConfig,
    FieldGroup,
    FileField,
    Form,
    FormFieldBase,
    FormStep,
    HiddenField,
    ListField,
    NumberField,
    ObjectListField,
    RadioField,
    SelectField,
    SelectOption,
    TextareaField,
    TextField,
    TimeField,
    UrlField,
    VisibilityRule,
    register_field_type,
    set_locale,
    validate_submission,
)

COUNTRIES = [
    SelectOption(value="uy", label="Uruguay"),
    SelectOption(value="ar", label="Argentina"),
]


def make(*content, strict=True):
    return Form(name="f", strict=strict, content=list(content))


def shown(field, value, strict=True, **kwargs):
    """El HTML del valor de un solo campo."""
    html = make(field, strict=strict).view({"a": value}, **kwargs)
    return re.fullmatch(
        r'<div class="cf-view"><dl><dt>.*?</dt><dd>(.*)</dd></dl></div>', html, re.S
    ).group(1)


@pytest.fixture
def spanish():
    set_locale("es")
    yield
    set_locale("en")


# --- Valores ---


@pytest.mark.parametrize("strict", [True, False])
@pytest.mark.parametrize(
    "field, value, expected",
    [
        (TextField(name="a", label="A"), "x", "x"),
        (TextareaField(name="a", label="A"), "x\r\ny", "x<br>y"),
        (NumberField(name="a", label="A"), 5.0, "5"),
        (NumberField(name="a", label="A"), "2.50", "2.5"),
        (NumberField(name="a", label="A"), Decimal("2.50"), "2.50"),
        (NumberField(name="a", label="A"), 0, "0"),
        (NumberField(name="a", label="A"), 1e-7, "0.0000001"),
        (NumberField(name="a", label="A"), "abc", "abc"),
        (CheckboxField(name="a", label="A"), True, "Yes"),
        (CheckboxField(name="a", label="A"), "on", "Yes"),
        (CheckboxField(name="a", label="A"), False, "No"),
        (DateField(name="a", label="A"), "2026-01-31", "2026-01-31"),
        (DateField(name="a", label="A"), "ayer", "ayer"),
        (DateTimeField(name="a", label="A"), "2026-01-31T09:05", "2026-01-31 09:05"),
        (TimeField(name="a", label="A"), "09:05:30", "09:05:30"),
        (RadioField(name="a", label="A", options=COUNTRIES), "uy", "Uruguay"),
        # Una opción que ya no existe
        (SelectField(name="a", label="A", options=COUNTRIES), "cl", "cl"),
        (
            SelectField(name="a", label="A", options=COUNTRIES, multiple=True),
            ["uy", "ar"],
            "<ul><li>Uruguay</li><li>Argentina</li></ul>",
        ),
        (
            CheckboxGroupField(name="a", label="A", options=COUNTRIES),
            ["ar"],
            "Argentina",
        ),
        (ListField(name="a", label="A"), ["x", "y"], "<ul><li>x</li><li>y</li></ul>"),
        (
            UrlField(name="a", label="A"),
            "https://e.com/?a=1&b",
            '<a href="https://e.com/?a=1&amp;b" rel="noopener noreferrer">'
            "https://e.com/?a=1&amp;b</a>",
        ),
        (UrlField(name="a", label="A"), "javascript:alert(1)", "javascript:alert(1)"),
    ],
)
def test_values(field, value, expected, strict):
    assert shown(field, value, strict) == expected


def test_spanish(spanish):
    assert shown(CheckboxField(name="a", label="A"), True) == "Sí"
    assert shown(DateField(name="a", label="A"), date(2026, 1, 31)) == "31/01/2026"
    moment = datetime(2026, 1, 31, 9, 5)
    assert shown(DateTimeField(name="a", label="A"), moment) == "31/01/2026 09:05"
    zoned = "2026-01-31T09:05:00-03:00"
    assert shown(DateTimeField(name="a", label="A"), zoned) == "31/01/2026 09:05 -03:00"


class Upload:
    def __init__(self, filename):
        self.filename = filename


@pytest.mark.parametrize(
    "value, expected",
    [
        (Upload("cv.pdf"), "cv.pdf"),
        ({"filename": "cv.pdf"}, "cv.pdf"),
        ("subidos/cv.pdf", "subidos/cv.pdf"),
        (
            "https://e.com/cv",
            '<a href="https://e.com/cv" rel="noopener noreferrer">https://e.com/cv</a>',
        ),
        (b"x" * 2048, "Attached file (2 KB)"),
        (io.BytesIO(b"x"), "Attached file (1 bytes)"),
        ("data:text/html;base64,PGI+", "Attached file (3 bytes)"),
        ("QUJD" * 1000, "Attached file (2.9 KB)"),
    ],
)
def test_files(value, expected):
    assert shown(FileField(name="a", label="A"), value) == expected


def test_everything_is_escaped():
    bad = '<script>"x"&</script>'
    form = make(
        FieldGroup(
            title=bad,
            description=bad,
            fields=[
                TextField(name="a", label=bad),
                TextareaField(name="b", label="B"),
                SelectField(
                    name="c", label="C", options=[SelectOption(value="1", label=bad)]
                ),
                FileField(name="d", label="D"),
                UrlField(name="e", label="E"),
                ListField(name="g", label="G"),
                ObjectListField(
                    name="h", label="H", fields=[TextField(name="i", label=bad)]
                ),
                ContentField(name="j", content=bad),
            ],
        )
    )
    data = {
        "a": bad,
        "b": bad,
        "c": "1",
        "d": Upload(bad),
        "g": [bad],
        "h": [{"i": bad}],
    }
    data["e"] = f'https://e.com/"onclick="x{bad}'
    for output_format in ("html", "html_bootstrap4", "html_bootstrap5"):
        html = form.view(data, output_format, formatters={"b": lambda value: value})
        tags = set()
        parser = HTMLParser()
        parser.handle_starttag = lambda tag, attrs: tags.add(
            (tag, *(k for k, _ in attrs))
        )
        parser.feed(html)
        assert not [tag for tag in tags if tag[0] == "script" or "onclick" in tag]


# --- Lo que falta ---


def test_missing_values_are_not_made_up():
    form = make(
        TextField(name="t", label="T", default_value="x"),
        SelectField(name="s", label="S", options=COUNTRIES, default_value="uy"),
        CheckboxField(name="k", label="K", checked=True),
    )
    assert re.findall("<dd>(.*?)</dd>", form.view({})) == ["—"] * 3
    assert form.view({}, show_empty=False) == '<div class="cf-view"></div>'
    # Un navegador no envía una casilla sin marcar, y un formulario común no lo aclara
    common = make(CheckboxField(name="k", label="K", checked=True), strict=False)
    assert "<dd>No</dd>" in common.view({})


def test_read_only_fields_show_their_value():
    form = make(
        TextField(name="t", label="T", readonly=True, default_value="x"),
        SelectField(
            name="s", label="S", readonly=True, options=COUNTRIES, default_value="uy"
        ),
        CheckboxField(name="k", label="K", readonly=True, checked=True),
    )
    assert re.findall("<dd>(.*?)</dd>", form.view({})) == ["x", "Uruguay", "Yes"]


def test_hidden_fields_and_visibility():
    rules = [VisibilityRule(field="k", value=True)]
    for strict in (True, False):
        form = make(
            CheckboxField(name="k", label="K"),
            TextField(name="t", label="Motivo", visible_when=rules),
            HiddenField(name="token", label="Token"),
            strict=strict,
        )
        data = {"k": False, "t": "guardado", "token": "secreto"}
        assert "Motivo" not in form.view(data)
        assert "guardado" in form.view({**data, "k": True})
        assert "guardado" in form.view(data, respect_visibility=False)
        assert "secreto" not in form.view(data, respect_visibility=False)


def test_dependent_options_use_their_label():
    config = DependentOptionsConfig(depends_on="p", options_map={"uy": COUNTRIES[1:]})
    form = make(
        TextField(name="p", label="P"),
        SelectField(name="a", label="A", options=[], dependent_options=config),
    )
    assert "<dd>Argentina</dd>" in form.view({"p": "uy", "a": "ar"})


# --- Estructura ---


def test_sections():
    form = make(
        FormStep(
            title="Paso",
            description="Texto",
            content=[
                TextField(name="a", label="A"),
                FieldGroup(title="Grupo", fields=[TextField(name="b", label="B")]),
                ContentField(name="c", content="**Aviso**"),
                TextField(name="d", label="D"),
            ],
        ),
        FormStep(title="Vacío", content=[TextField(name="e", label="E")]),
    )
    assert form.view({"a": "1", "b": "2", "d": "4"}, show_empty=False) == (
        '<div class="cf-view"><section><h2>Paso</h2><p>Texto</p>'
        "<dl><dt>A</dt><dd>1</dd></dl>"
        "<section><h3>Grupo</h3><dl><dt>B</dt><dd>2</dd></dl></section>"
        "<p><strong>Aviso</strong></p>"
        "<dl><dt>D</dt><dd>4</dd></dl></section></div>"
    )


ITEMS = ObjectListField(
    name="a",
    label="A",
    fields=[
        TextField(name="p", label="Producto"),
        NumberField(name="q", label="Cantidad"),
        TextField(
            name="r", label="Nota", visible_when=[VisibilityRule(field="p", value="x")]
        ),
    ],
)


@pytest.mark.parametrize("strict", [True, False])
def test_object_list(strict):
    rows = [{"p": "x", "q": 2, "r": "n"}, {"p": "y", "r": "oculta"}, "roto"]
    assert shown(ITEMS, rows, strict) == (
        '<table><thead><tr><th scope="col">Producto</th><th scope="col">Cantidad</th>'
        '<th scope="col">Nota</th></tr></thead><tbody>'
        "<tr><td>x</td><td>2</td><td>n</td></tr>"
        "<tr><td>y</td><td>—</td><td>—</td></tr>"
        '<tr><td colspan="3">roto</td></tr></tbody></table>'
    )
    assert "<td>x</td>" in shown(ITEMS, '[{"p": "x"}]', strict)


def test_formatters():
    price = {"a.q": lambda value: f"$ {value:.2f}", "a.p": str.upper}
    assert "<td>X</td><td>$ 2.00</td>" in shown(
        ITEMS, [{"p": "x", "q": 2}], formatters=price
    )
    total = NumberField(name="a", label="A")
    formatters = {"a": lambda value: f"<{value}>"}
    assert shown(total, 5, formatters=formatters) == "&lt;5&gt;"
    assert shown(total, None, formatters=formatters) == "—"  # no se llama sin valor


def test_bootstrap_and_invalid_format():
    html = make(ITEMS).view({"a": [{"p": "x"}]}, "html_bootstrap5")
    assert '<dl class="row"><dt class="col-sm-4">' in html
    assert '<div class="table-responsive"><table class="table' in html
    with pytest.raises(ValueError):
        make(ITEMS).view({}, "json_schema")


class StarsField(FormFieldBase):
    field_type: str = "stars_view"


def test_custom_field():
    register_field_type(StarsField)
    field = StarsField(name="a", label="A")
    assert shown(field, 4) == "4"
    assert shown(field, 4, formatters={"a": lambda value: "★" * int(value)}) == "★★★★"


def test_shows_what_was_validated_without_changing_it():
    form = make(
        NumberField(name="n", label="N"), CheckboxField(name="k", label="K"), ITEMS
    )
    data = validate_submission(
        form, {"n": "5", "k": "", "a": '[{"p": "y", "q": "3"}]'}
    )["data"]
    before, copy = form.model_dump_json(), repr(data)
    assert re.findall("<d[dt]>(.*?)</d[dt]>", form.view(data))[:4] == [
        "N",
        "5",
        "K",
        "No",
    ]
    assert (form.model_dump_json(), repr(data)) == (before, copy)

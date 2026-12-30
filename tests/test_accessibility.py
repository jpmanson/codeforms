"""Lo que lee un lector de pantalla en el HTML."""

import re

import pytest

from codeforms import (
    CheckboxField,
    CheckboxGroupField,
    FieldGroup,
    Form,
    FormStep,
    ObjectListField,
    RadioField,
    SelectField,
    SelectOption,
    TextField,
)

from .test_strict_browser import run_in_browser

OPTIONS = [
    SelectOption(value="uy", label="Uruguay"),
    SelectOption(value="ar", label="Argentina"),
]


def tags(html):
    """Los atributos de cada elemento, en orden."""
    return [
        {"tag": tag, **dict(re.findall(r'([\w-]+)="([^"]*)"', attributes))}
        for tag, attributes in re.findall(r"<(\w+)([^>]*)>", html)
    ]


def find(html, **wanted):
    wanted = {key.replace("_", "-"): value for key, value in wanted.items()}
    found = [tag for tag in tags(html) if wanted.items() <= tag.items()]
    assert len(found) == 1, found
    return found[0]


def strict(*content):
    return Form(name="f", strict=True, content=list(content)).export("html")["output"]


def common(*content, **kwargs):
    return Form(name="f", content=list(content)).export("html", **kwargs)["output"]


def test_help_and_error_describe_the_control():
    field = TextField(name="a", label="A", help_text="Help", required=True)
    html = strict(field)
    control = find(html, name="a")
    assert control["aria-describedby"] == f"{field.id}_help {field.id}_error"
    for html_id in control["aria-describedby"].split():
        find(html, id=html_id)


@pytest.mark.parametrize(
    "field, role, required",
    [
        (RadioField(name="a", label="A", options=OPTIONS), "radiogroup", "true"),
        (CheckboxGroupField(name="a", label="A", options=OPTIONS), "group", None),
        (ObjectListField(name="a", label="A"), "group", None),
    ],
)
def test_groups_of_a_strict_form(field, role, required):
    field.required = True
    group = find(strict(field), aria_labelledby=f"{field.id}_label")
    assert group["role"] == role
    assert group["aria-describedby"] == f"{field.id}_error"
    assert group.get("aria-required") == required  # un ``group`` no lo admite


def test_a_readonly_field_is_not_announced_as_required():
    field = TextField(name="a", label="A", required=True, readonly=True)
    assert "aria-required" not in find(strict(field), name="a")


def test_attributes_of_a_strict_form():
    attributes = {
        "autocomplete": "email",
        "aria-describedby": "mine",
        "store_to": "x",
        "onclick": "x",
    }
    field = TextField(name="a", label="A", attributes=attributes)
    control = find(strict(field), name="a")
    assert control["autocomplete"] == "email"
    assert control["aria-describedby"] == f"mine {field.id}_error"
    assert not {"store_to", "onclick"} & set(control)


@pytest.mark.parametrize("make", [strict, lambda *c: common(*c, accessible=True)])
def test_steps_and_groups_have_a_name_and_a_description(make):
    group = FieldGroup(title="G", description="D", fields=[])
    step = FormStep(title="S", content=[group])
    html = make(step)
    title_id = find(html, tag="section")["aria-labelledby"]
    assert find(html, id=title_id)["tag"] == "h2"
    description_id = find(html, tag="fieldset")["aria-describedby"]
    assert find(html, id=description_id)["tag"] == "p"


def test_a_common_form_only_changes_if_asked():
    fields = [
        TextField(name="t", label="T", help_text="H"),
        RadioField(name="r", label="R", options=OPTIONS, help_text="H"),
        FieldGroup(title="G", description="D", fields=[]),
    ]
    html = common(*fields, id="f")
    assert "aria-" not in html
    assert "role=" not in html
    assert common(*fields, id="f", accessible=False) == html


@pytest.mark.parametrize(
    "output_format", ["html", "html_bootstrap4", "html_bootstrap5"]
)
def test_accessible_common_form(output_format):
    text = TextField(
        name="t", label="T", help_text="<H>", attributes={"aria-describedby": "mine"}
    )
    radio = RadioField(name="r", label="R", options=OPTIONS, required=True)
    checks = CheckboxGroupField(name="g", label="G", options=OPTIONS, help_text="H")
    select = SelectField(name="s", label="S", options=OPTIONS, help_text="H")
    single = CheckboxField(name="k", label="K", help_text="H")
    form = Form(name="f", content=[text, radio, checks, select, single])
    html = form.export(output_format, accessible=True)["output"]

    assert find(html, name="t")["aria-describedby"] == f"mine {text.id}_help"
    assert html.count("aria-describedby") == 4
    group = find(html, role="radiogroup")
    assert group["aria-labelledby"] == f"{radio.id}_label"
    assert group["aria-required"] == "true"
    assert find(html, role="group")["aria-describedby"] == f"{checks.id}_help"
    for field in (select, single):
        assert find(html, name=field.name)["aria-describedby"] == f"{field.id}_help"
    ids = {tag["id"] for tag in tags(html) if "id" in tag}
    for tag in tags(html):
        assert tag.get("for", tag.get("id")) in {None, *ids}
        for name in ("aria-labelledby", "aria-describedby"):
            assert set(tag.get(name, "").split()) <= {*ids, "mine"}
    assert html.count("<div") == html.count("</div>")
    assert html.count("<label") == html.count("</label>")


SCRIPT = """
addEventListener("load", function () {
  var form = document.getElementById("f"), out = {};
  function by(name) { return form.querySelector('[name="' + name + '"]'); }
  function rows() { return Array.from(form.querySelectorAll("[data-cf-row]")); }
  function sub(row) { return rows()[row].querySelector('[data-cf-sub="code"]'); }
  function set(el, value) {
    el.value = value;
    el.dispatchEvent(new Event("input", {bubbles: true}));
    el.dispatchEvent(new Event("change", {bubbles: true}));
  }
  function invalid() {
    return Array.from(form.querySelectorAll('[aria-invalid="true"]')).map(function (el) {
      return el.name || el.getAttribute("role") || rows().indexOf(el.closest("[data-cf-row]"));
    });
  }
  function names() {
    return rows().map(function (row) {
      return [row.getAttribute("aria-label"),
        row.querySelector("[data-cf-remove]").getAttribute("aria-label")];
    });
  }
  function active() {
    var el = document.activeElement, row = el.closest("[data-cf-row]");
    var kind = el.hasAttribute("data-cf-remove") ? "remove"
      : el.hasAttribute("data-cf-add") ? "add" : el.name || el.getAttribute("data-cf-sub");
    return row ? [kind, rows().indexOf(row)] : [kind];
  }
  function send() { form.querySelector('[type="submit"]').click(); }
  function finish() {
    var pre = document.createElement("pre");
    pre.id = "result";
    pre.textContent = JSON.stringify(out);
    document.body.appendChild(pre);
  }
  try {
    out.names = names();
    send();
    out.sent = {invalid: invalid(), focus: active()};
    setTimeout(function () {
      out.alerts = Array.from(document.querySelectorAll('[role="alert"]'))
        .map(function (el) { return el.textContent; });
      set(by("name"), "x");
      out.corrected = invalid();
      by("dest").click();
      set(sub(0), "1");
      out.nextRow = {invalid: invalid(), described: sub(1).getAttribute("aria-describedby"),
        first: sub(0).getAttribute("aria-describedby")};
      send();
      out.rowFocus = active();
      rows()[1].querySelector("[data-cf-remove]").click();
      out.removed = {names: names(), focus: active(), invalid: invalid()};
      form.querySelector("[data-cf-add]").click();
      out.added = {names: names(), focus: active()};
      rows()[0].querySelector("[data-cf-remove]").click();
      out.removedFirst = {names: names(), focus: active()};
      rows()[0].querySelector("[data-cf-remove]").click();
      out.empty = active();
      finish();
    }, 100);
  } catch (error) { out.error = String(error); finish(); }
});
"""


def test_errors_and_focus_in_a_browser(tmp_path):
    items = ObjectListField(
        name="items",
        label="Items",
        min_items=2,
        fields=[
            TextField(name="code", label="Code", required=True),
            TextField(name="note", label="Note"),
        ],
    )
    content = [
        TextField(name="name", label="Name", required=True),
        TextField(name="other", label="Other"),
        RadioField(name="dest", label="Dest", options=OPTIONS, required=True),
        items,
    ]
    form = Form(name="f", strict=True, content=content)
    result = run_in_browser(form, SCRIPT, tmp_path)

    row = [["Row 1", "Remove: Row 1"], ["Row 2", "Remove: Row 2"]]
    assert result["names"] == row
    # Solo lo que está mal: ni el resto de la fila ni cada opción
    assert result["sent"] == {"invalid": ["name", "radiogroup", 0], "focus": ["name"]}
    assert result["alerts"] == ["Fields to fix: 3"]
    assert result["corrected"] == ["radiogroup", 0]
    assert result["nextRow"] == {
        "invalid": [1],
        "described": f"{items.id}_error",
        "first": None,
    }
    assert result["rowFocus"] == ["code", 1]
    assert result["removed"]["names"] == row[:1]
    assert result["removed"]["focus"] == ["remove", 0]
    assert result["added"] == {"names": row, "focus": ["code", 1]}
    assert result["removedFirst"] == {"names": row[:1], "focus": ["remove", 0]}
    assert result["empty"] == ["add"]

"""Ejecuta strict_runtime.js en un navegador real y compara con lo que valida el servidor."""

import html as html_lib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from codeforms import (
    ContentField,
    DependentOptionsConfig,
    FileField,
    Form,
    NumberField,
    ObjectListField,
    RadioField,
    SelectField,
    SelectOption,
    TextareaField,
    TextField,
    ValidationRule,
    VisibilityRule,
    validate_submission,
)

MAC = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

SCRIPT = """
addEventListener("load", function () {
  var form = document.getElementById("f"), out = {};
  function set(el, value) {
    el.value = value;
    el.dispatchEvent(new Event("input", {bubbles: true}));
  }
  function by(name) { return form.querySelector('[name="' + name + '"]'); }
  function sub(row, name) {
    return document.querySelectorAll("[data-cf-row]")[row]
      .querySelector('[data-cf-sub="' + name + '"]');
  }
  function values(select) { return Array.from(select.options).map(function (o) { return o.value; }); }
  function shown(el) { return el.offsetParent !== null; }
  function snapshot() {
    var data = {};
    new FormData(form).forEach(function (value, key) {
      if (typeof value === "string") data[key] = value;
    });
    return {valid: window.codeformsValidate.f(), data: data,
      errors: Array.from(form.querySelectorAll(".cf-error")).filter(shown)
        .map(function (el) { return el.closest("[data-cf-field]").dataset.cfField; })};
  }
  try {
    out.initial = {cities: values(by("ciudad")), chosen: by("ciudad").value};
    out.start = snapshot();
    set(by("pais"), "ar");
    out.changed = {cities: values(by("ciudad")), chosen: by("ciudad").value,
      zones: Array.from(form.querySelectorAll('[name="zona"]')).filter(shown)
        .map(function (el) { return el.value; })};
    out.missing = snapshot();
    set(by("ciudad"), "cba");
    set(by("nota"), "x");
    out.kept = by("ciudad").value;
    out.filled = snapshot();
    set(by("n"), "0.35"); out.badStep = snapshot();
    set(by("n"), "0"); out.atMinimum = snapshot();
    set(by("n"), "1"); out.atMaximum = snapshot();
    set(by("n"), "0.3"); out.goodStep = snapshot();
    set(by("nota"), "ab\\ncd"); out.lines = snapshot();
    set(by("pais"), "aq"); out.noOptions = snapshot();

    form.querySelector("[data-cf-add]").click();
    out.row = {text: shown(document.querySelector('[data-cf-cell="aviso"]')),
      detail: shown(sub(0, "detalle"))};
    out.rowHidden = snapshot();
    set(sub(0, "tipo"), "otro");
    out.rowShown = {detail: shown(sub(0, "detalle"))};
    out.rowMissing = snapshot();
    set(sub(0, "detalle"), "algo");
    set(sub(0, "id"), "9007199254740993");
    out.rowFilled = snapshot();
    set(sub(0, "tipo"), "uno");
    out.rowBack = snapshot();

    var pick = function (name, files) {
      var transfer = new DataTransfer();
      files.forEach(function (f) {
        transfer.items.add(new File(["x".repeat(f[1])], f[0], {type: f[2] || ""}));
      });
      by(name).files = transfer.files;
      return snapshot().errors;
    };
    out.files = {
      good: pick("pdf", [["a.PDF", 10]]), big: pick("pdf", [["a.pdf", 11]]),
      type: pick("pdf", [["a.exe", 1]]), none: pick("pdf", []),
      images: pick("fotos", [["a.png", 1, "image/png"], ["b", 1, "image/gif"]]),
      many: pick("fotos", [["a.png", 1], ["b.png", 1], ["c.png", 1]]),
      notImage: pick("fotos", [["a.txt", 1, "text/plain"]]), cleared: pick("fotos", []),
      // Windows informa otro tipo para un .csv: lo decide el servidor
      csv: pick("csv", [["a.csv", 1, "application/vnd.ms-excel"]])
    };
  } catch (error) { out.error = String(error.stack); }
  var result = document.createElement("pre");
  result.id = "result";
  result.textContent = JSON.stringify(out);
  document.body.append(result);
});
"""


def options(*values):
    return [SelectOption(value=value, label=value.upper()) for value in values]


def build_form():
    cities = DependentOptionsConfig(
        depends_on="pais",
        options_map={"ar": options("cba", "ros"), "uy": options("mvd")},
    )
    zones = DependentOptionsConfig(
        depends_on="pais", options_map={"ar": options("n", "s"), "uy": options("s")}
    )
    return Form(
        name="f",
        strict=True,
        content=[
            SelectField(
                name="pais",
                label="P",
                options=options("ar", "uy", "aq"),
                default_value="uy",
            ),
            SelectField(
                name="ciudad",
                label="C",
                required=True,
                options=[],
                default_value="mvd",
                dependent_options=cities,
            ),
            RadioField(name="zona", label="Z", options=[], dependent_options=zones),
            NumberField(
                name="n",
                label="N",
                step=0.1,
                validation_rules=[
                    ValidationRule(type="gt", value=0, message="gt"),
                    ValidationRule(type="lt", value=1, message="lt"),
                ],
            ),
            TextareaField(name="nota", label="T", maxlength=5),
            FileField(name="pdf", label="A", accept=".pdf", max_size=10),
            FileField(
                name="fotos", label="F", accept="image/*", multiple=True, max_files=2
            ),
            FileField(name="csv", label="V", accept="text/csv"),
            ObjectListField(
                name="l",
                label="L",
                fields=[
                    ContentField(name="aviso", content="Aviso"),
                    SelectField(name="tipo", label="T", options=options("uno", "otro")),
                    TextField(
                        name="detalle",
                        label="D",
                        required=True,
                        visible_when=[VisibilityRule(field="tipo", value="otro")],
                    ),
                    NumberField(name="id", label="I"),
                ],
            ),
        ],
    )


@pytest.fixture(scope="module")
def browser(tmp_path_factory):
    return run_in_browser(build_form(), SCRIPT, tmp_path_factory.mktemp("browser"))


def run_in_browser(form, script, folder):
    names = ("google-chrome", "chromium", "chromium-browser", "chrome")
    chrome = next(filter(None, map(shutil.which, names)), None)
    if chrome is None and Path(MAC).exists():
        chrome = MAC
    if chrome is None:
        if os.environ.get("CI"):
            pytest.fail("Chrome is required in CI")
        pytest.skip("Chrome is not installed")

    exported = form.export("html", id="f", submit=True)
    page = folder / "page.html"
    page.write_text(
        f"<!DOCTYPE html><meta charset=utf-8><body>{exported['output']}"
        f"{exported['javascript_validation_code']}<script>{script}</script>",
        encoding="utf-8",
    )
    command = [
        chrome,
        "--headless",
        "--disable-gpu",
        "--no-first-run",
        f"--user-data-dir={folder / 'profile'}",
        "--virtual-time-budget=2000",
        "--dump-dom",
        page.as_uri(),
    ]
    if os.environ.get("CI"):
        command.insert(1, "--no-sandbox")
    done = subprocess.run(command, capture_output=True, timeout=60)
    dom = done.stdout.decode("utf-8")
    match = re.search(r'<pre id="result">(.*?)</pre>', dom, re.S)
    assert match, done.stderr.decode("utf-8", "replace")[-2000:]
    result = json.loads(html_lib.unescape(match.group(1)))
    assert "error" not in result, result["error"]
    return result


def test_options_follow_the_other_field(browser):
    assert browser["initial"] == {"cities": ["", "mvd"], "chosen": "mvd"}
    assert browser["changed"] == {
        "cities": ["", "cba", "ros"],
        "chosen": "",
        "zones": ["n", "s"],
    }
    assert browser["kept"] == "cba"


def test_rows_show_their_text_and_conditional_fields(browser):
    assert browser["row"] == {"text": True, "detail": False}
    assert browser["rowShown"] == {"detail": True}
    assert json.loads(browser["rowFilled"]["data"]["l"]) == [
        {"tipo": "otro", "detalle": "algo", "id": "9007199254740993"}
    ]
    assert "detalle" not in json.loads(browser["rowBack"]["data"]["l"])[0]


@pytest.mark.parametrize(
    "moment, errors",
    [
        ("start", []),
        ("missing", ["ciudad"]),
        ("filled", []),
        ("badStep", ["n"]),
        ("atMinimum", ["n"]),
        ("atMaximum", ["n"]),
        ("goodStep", []),
        ("lines", []),
        ("noOptions", []),
        ("rowHidden", []),
        ("rowMissing", ["l"]),
        ("rowFilled", []),
        ("rowBack", []),
    ],
)
def test_browser_and_server_agree(browser, moment, errors):
    state = browser[moment]
    assert (state["valid"], state["errors"]) == (not errors, errors)
    result = validate_submission(build_form(), state["data"])
    assert sorted({e["field"].split("[")[0] for e in result["errors"]}) == errors


def test_files(browser):
    assert browser["files"] == {
        "good": [],
        "big": ["pdf"],
        "type": ["pdf"],
        "none": [],
        "images": [],
        "many": ["fotos"],
        "notImage": ["fotos"],
        "cleared": [],
        "csv": [],
    }

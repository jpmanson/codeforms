"""Un grupo de casillas obligatorio pide una opción, no todas."""

import pytest

from codeforms import CheckboxGroupField, Form, SelectOption, validate_submission

from .test_strict_browser import run_in_browser

SCRIPT = """
addEventListener("load", function () {
  var form = document.getElementById("f"), out = {}, sent, message;
  window.alert = function (text) { message = text; };
  form.addEventListener("submit", function (event) {
    sent = !event.defaultPrevented;
    event.preventDefault();
  });
  function send() {
    sent = false;
    message = null;
    form.querySelector('[type="submit"]').click();
    return {sent: sent, message: message};
  }
  out.none = send();
  form.querySelector('[value="uy"]').click();
  out.one = send();
  var pre = document.createElement("pre");
  pre.id = "result";
  pre.textContent = JSON.stringify(out);
  document.body.appendChild(pre);
});
"""


def build_form(*values):
    options = [SelectOption(value=value, label=value) for value in values]
    group = CheckboxGroupField(name="g", label="Group", options=options, required=True)
    return Form(name="f", content=[group])


def test_one_option_is_enough_in_a_browser(tmp_path):
    result = run_in_browser(build_form("uy", "ar"), SCRIPT, tmp_path)
    assert not result["none"]["sent"]
    assert "Group" in result["none"]["message"]
    assert result["one"] == {"sent": True, "message": None}


@pytest.mark.parametrize("data, success", [({}, False), ({"g": ["uy"]}, True)])
def test_the_server_agrees(data, success):
    assert validate_submission(build_form("uy", "ar"), data)["success"] is success


@pytest.mark.parametrize(
    "output_format", ["html", "html_bootstrap4", "html_bootstrap5"]
)
def test_html(output_format):
    def html(*values):
        return build_form(*values).export(output_format)["output"]

    assert "required" not in html("uy", "ar")
    assert html("uy").count('required="required"') == 1

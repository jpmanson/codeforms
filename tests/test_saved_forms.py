"""Un formulario guardado por una versión vieja funciona igual en esta.

``data/saved_by_0_2_4.json`` se generó con codeforms 0.2.4: no hay que regenerarlo.
"""

import json
from pathlib import Path

import pytest

import codeforms
from codeforms import Form

SAVED = json.loads(
    (Path(__file__).parent / "data" / "saved_by_0_2_4.json").read_text("utf-8")
)


@pytest.fixture
def form():
    return Form.loads(json.dumps(SAVED["form"]))


@pytest.mark.parametrize("name", ["validate_form_data", "validate_form_data_dynamic"])
def test_deprecated_functions_give_the_same_result(form, name):
    for data, expected in zip(SAVED["submissions"], SAVED[name]):
        with pytest.warns(DeprecationWarning):
            result = getattr(codeforms, name)(form, data)
        assert json.loads(json.dumps(result)) == expected, data


@pytest.mark.parametrize("output_format", list(SAVED["html"]))
def test_same_html(form, output_format):
    assert form.export(output_format)["output"] == SAVED["html"][output_format]

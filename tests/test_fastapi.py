"""Integración con FastAPI, con pedidos reales a una aplicación de prueba."""

import pytest
from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient
from starlette.responses import HTMLResponse

from codeforms import (
    CheckboxField,
    CheckboxGroupField,
    DateField,
    EmailField,
    FileField,
    Form,
    FormStep,
    ListField,
    NumberField,
    ObjectListField,
    SelectField,
    SelectOption,
    TextField,
    VisibilityRule,
    validate_submission,
)
from codeforms.fastapi import FormDependency, read_submission


def options(*values):
    return [SelectOption(value=value, label=value) for value in values]


def client(form, **kwargs):
    app = FastAPI()
    dependency = FormDependency(form, **kwargs)

    @app.post("/", openapi_extra=dependency.openapi_extra)
    async def endpoint(data: dict = Depends(dependency)):
        return {
            name: [item.filename for item in value]
            if isinstance(value, list) and value and hasattr(value[0], "filename")
            else getattr(value, "filename", value)
            for name, value in data.items()
        }

    return TestClient(app)


def make(*content, strict=True):
    return Form(name="f", strict=strict, content=list(content))


def test_json_and_html_give_the_same_data():
    api = client(
        make(
            TextField(name="a", label="A", required=True),
            NumberField(name="n", label="N"),
            CheckboxField(name="k", label="K"),
            CheckboxGroupField(name="g", label="G", options=options("x", "y")),
            SelectField(name="m", label="M", options=options("x", "y"), multiple=True),
            ObjectListField(
                name="l", label="L", fields=[NumberField(name="q", label="Q")]
            ),
            EmailField(name="e", label="E"),
        )
    )
    expected = {
        "a": "ñ",
        "n": 5,
        "k": True,
        "g": ["x", "y"],
        "m": ["x"],
        "l": [{"q": 1}],
    }
    assert api.post("/", json=expected).json() == expected
    sent = {
        "a": "ñ",
        "n": "5",
        "k": "on",
        "g": ["x", "y"],
        "m": "x",
        "l": '[{"q": "1"}]',
    }
    response = api.post("/", data={**sent, "e": "", "csrf_token": "z"})
    assert (response.status_code, response.json()) == (200, expected)


def test_errors_use_the_format_of_fastapi():
    api = client(
        make(
            TextField(name="clave", label="Clave", pattern=r"^\d+$"),
            ObjectListField(
                name="l",
                label="L",
                fields=[TextField(name="q", label="Q", required=True)],
            ),
        )
    )
    response = api.post("/", json={"clave": "secreto", "l": [{"q": "x"}, {}]})
    assert response.status_code == 422
    errors = response.json()["detail"]
    assert [error["loc"] for error in errors] == [
        ["body", "clave"],
        ["body", "l", 1, "q"],
    ]
    assert all(error["msg"] and error["type"] == "form_error" for error in errors)
    assert "secreto" not in response.text


@pytest.mark.parametrize(
    "content, content_type, status, kind",
    [
        ("{mal", "application/json", 422, "json_invalid"),
        (b"\xff\xfe\xff", "application/json", 422, "json_invalid"),
        ("[" * 200_000, "application/json", 422, "json_invalid"),
        ("[1]", "application/json", 422, "dict_type"),
        ("a=1", "text/plain", 415, None),
        ("{}", None, 415, None),
    ],
)
def test_bodies_that_cannot_be_read(content, content_type, status, kind):
    headers = {"content-type": content_type} if content_type else {}
    api = client(make(TextField(name="a", label="A")))
    response = api.post("/", content=content, headers=headers)
    assert response.status_code == status
    if kind:
        assert response.json()["detail"][0]["type"] == kind


def test_other_json_content_types():
    api = client(make(TextField(name="a", label="A")))
    headers = {"content-type": "application/vnd.api+json; charset=utf-8"}
    assert api.post("/", content='{"a": "x"}', headers=headers).json() == {"a": "x"}


def test_files():
    api = client(
        make(
            FileField(name="uno", label="U", required=True),
            FileField(name="varios", label="V", multiple=True),
        )
    )
    file = ("a.txt", b"hola")
    sent = [("uno", file), ("varios", file), ("varios", ("b.txt", b"x"))]
    assert api.post("/", files=sent).json() == {
        "uno": "a.txt",
        "varios": ["a.txt", "b.txt"],
    }

    # Así envía un navegador un campo de archivo que quedó vacío
    body = (
        '--x\r\nContent-Disposition: form-data; name="uno"; filename=""\r\n'
        "Content-Type: application/octet-stream\r\n\r\n\r\n--x--\r\n"
    )
    headers = {"content-type": "multipart/form-data; boundary=x"}
    response = api.post("/", content=body, headers=headers)
    assert [error["loc"] for error in response.json()["detail"]] == [["body", "uno"]]


def test_list_field_from_html():
    api = client(make(ListField(name="l", label="L")))
    for sent in (["a", "b"], '["a", "b"]'):
        assert api.post("/", data={"l": sent}).json() == {"l": ["a", "b"]}
    assert api.post("/", data={"l": "a"}).json() == {"l": ["a"]}


def test_common_form_with_optional_fields_left_empty():
    api = client(
        make(
            EmailField(name="e", label="E"),
            NumberField(name="n", label="N"),
            DateField(name="d", label="D"),
            SelectField(name="s", label="S", options=options("x")),
            TextField(name="t", label="T"),
            strict=False,
        )
    )
    response = api.post("/", data={"e": "", "n": "", "d": "", "s": "", "t": ""})
    assert (response.status_code, response.json()) == (200, {"t": ""})


def test_common_form_does_not_restore_a_deleted_default():
    api = client(make(NumberField(name="n", label="N", default_value=5), strict=False))
    assert api.post("/", data={"n": ""}).status_code == 422


def test_visibility_and_steps():
    form = make(
        FormStep(title="1", content=[TextField(name="a", label="A", required=True)]),
        FormStep(
            title="2",
            content=[
                TextField(
                    name="b",
                    label="B",
                    required=True,
                    visible_when=[VisibilityRule(field="a", value="si")],
                )
            ],
        ),
    )
    assert client(form).post("/", json={"a": "no"}).json() == {"a": "no"}
    assert client(form, step=0).post("/", json={"a": "si"}).json() == {"a": "si"}
    assert client(form, step=1).post("/", json={"a": "si"}).status_code == 422
    everything = client(form, respect_visibility=False)
    assert everything.post("/", json={"a": "no"}).status_code == 422


def body_schemas(api):
    api_schema = api.get("/openapi.json").json()
    return api_schema["paths"]["/"]["post"]["requestBody"]["content"]


def test_openapi():
    content = body_schemas(client(make(TextField(name="a", label="A", required=True))))
    assert set(content) == {"application/json", "application/x-www-form-urlencoded"}
    schema = content["application/json"]["schema"]
    assert schema["required"] == ["a"] and "$schema" not in schema
    assert set(body_schemas(client(make(FileField(name="a", label="A"))))) == {
        "multipart/form-data"
    }


def test_openapi_of_one_step():
    form = make(
        FormStep(title="1", content=[TextField(name="a", label="A")]),
        FormStep(title="2", content=[TextField(name="b", label="B")]),
    )
    schema = body_schemas(client(form, step=1))["application/json"]["schema"]
    assert list(schema["properties"]) == ["b"]


def test_show_the_form_again_with_its_errors():
    form = make(
        SelectField(name="s", label="S", options=options("x", "y")),
        TextField(name="a", label="A", required=True),
    )
    app = FastAPI()

    @app.post("/")
    async def endpoint(request: Request):
        data = await read_submission(request, form)
        result = validate_submission(form, data)
        filled = form.model_copy(deep=True).set_default_values(data)
        status = 200 if result["success"] else 422
        return HTMLResponse(filled.export("html")["output"], status)

    response = TestClient(app).post("/", data={"s": "y", "a": " "})
    assert response.status_code == 422
    assert '<option value="y" selected>' in response.text
    assert form.fields[0].default_value is None  # el original no cambia

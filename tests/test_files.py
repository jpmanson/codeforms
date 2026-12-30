"""Tamaño, cantidad y tipo de los archivos de un FileField."""

import base64
import io

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from jsonschema import Draft7Validator
from pydantic import ValidationError

from codeforms import (
    FileField,
    Form,
    TextField,
    from_json_schema,
    set_locale,
    to_formjs,
    validate_submission,
)
from codeforms.fastapi import FormDependency
from codeforms.files import file_size, format_size


class Upload:
    """Como el FileStorage de Flask: el tamaño se lee del contenido."""

    def __init__(self, filename, content=b"x", content_type=""):
        self.filename = filename
        self.name = "campo"  # Flask guarda acá el nombre del campo
        self.stream = io.BytesIO(content)
        self.content_type = content_type
        self.content_length = 0


class DjangoUpload:
    def __init__(self, name, size, content_type):
        self.name, self.size, self.content_type = name, size, content_type

    def read(self):
        raise AssertionError("no hace falta leerlo")


def make(strict=True, required=False, **kwargs):
    return Form(
        name="f",
        strict=strict,
        fields=[FileField(name="a", label="A", required=required, **kwargs)],
    )


def messages(form, value):
    return [
        error["message"] for error in validate_submission(form, {"a": value})["errors"]
    ]


def b64(content):
    return base64.b64encode(content).decode()


# --- Tamaño y cantidad ---


@pytest.mark.parametrize("strict", [True, False])
@pytest.mark.parametrize(
    "build",
    [
        lambda n: Upload("a.txt", b"x" * n),
        lambda n: DjangoUpload("a.txt", n, "text/plain"),
        lambda n: io.BytesIO(b"x" * n),
        lambda n: b"x" * n,
        lambda n: b64(b"x" * n),
        lambda n: b64(b"x" * n).rstrip("="),
        lambda n: "data:text/plain;base64," + b64(b"x" * n),
    ],
)
def test_max_size(strict, build):
    form = make(strict, max_size=10)
    assert messages(form, build(10)) == []
    assert messages(form, build(11)) == ["The file must not be larger than 10 bytes"]


def test_size_keeps_the_position():
    stream = io.BytesIO(b"abcdef")
    stream.seek(2)
    assert (file_size(stream), stream.tell()) == (6, 2)


@pytest.mark.parametrize("strict", [True, False])
@pytest.mark.parametrize(
    "value", ["C:\\fakepath\\a.pdf", "data:text/plain,hola", 5, {"size": 1}]
)
def test_with_a_limit_what_is_not_a_file_is_invalid(strict, value):
    assert messages(make(strict, max_size=10), value) == ["Invalid file"]


@pytest.mark.parametrize("strict", [True, False])
def test_max_files(strict):
    form = make(strict, multiple=True, max_files=2, max_size=5)
    small, big = Upload("a.txt"), Upload("b.txt", b"x" * 6)
    assert messages(form, [small, small]) == []
    assert messages(form, [small] * 3) == ["Maximum number of files is 2"]
    assert messages(form, [big, big]) == ["The file must not be larger than 5 bytes"]


# --- Tipo ---


@pytest.mark.parametrize(
    "accept, name, declared, expected",
    [
        (".pdf", "a.pdf", "", True),
        (".pdf", "A.PDF", "", True),
        ("pdf", "a.pdf", "", True),
        (".pdf", "a.exe", "application/pdf", False),
        (".pdf", "a.pdf.exe", "", False),
        (".tar.gz", "a.tar.gz", "", True),
        ("image/*,.pdf", "a.png", "image/png", True),
        ("image/*,.pdf", "a.pdf", "application/pdf", True),
        ("image/*", "a.html", "image/png", False),  # manda la extensión
        ("image/*", "foto", "image/png", True),
        ("image/*", "foto", "text/html", False),
        ("image/*", "foto", "", False),
        ("image/*", "a.raro", "image/raro", True),
        ("text/csv", "a.csv", "application/vnd.ms-excel", True),  # así lo envía Windows
        ("audio/wav", "a.wav", "audio/wav", True),
        ("image/jpeg", "a.jpg", "image/jpg; x=1", True),
        ("*/*", "a.exe", "", True),
        ("", "a.exe", "", True),
    ],
)
def test_accept(accept, name, declared, expected):
    form = make(accept=accept)
    assert (messages(form, Upload(name, content_type=declared)) == []) is expected
    assert (messages(form, DjangoUpload(name, 1, declared)) == []) is expected
    # Un formulario común no lo controla: solo lo usa el navegador para elegir
    assert messages(make(False, accept=accept), Upload(name)) == []


def test_accept_on_base64():
    form = make(accept="image/png,.pdf")
    content = b64(b"x")
    assert messages(form, f"data:image/png;base64,{content}") == []
    assert messages(form, f"data:application/pdf;base64,{content}") == []
    assert messages(form, f"data:text/html;base64,{content}") != []
    assert messages(form, content) == []  # no dice de qué tipo es


# --- Formularios estrictos ---


def test_file_not_chosen():
    empty = Upload("")
    assert len(messages(make(required=True), empty)) == 1
    assert validate_submission(make(), {"a": empty})["data"] == {}
    many = make(multiple=True)
    file = Upload("a.txt")
    assert validate_submission(many, {"a": [empty, file]})["data"] == {"a": [file]}


def test_one_or_many():
    file = Upload("a.txt")
    assert validate_submission(make(), {"a": [file]})["data"] == {"a": file}
    assert validate_submission(make(multiple=True), {"a": file})["data"] == {
        "a": [file]
    }
    assert messages(make(), [file, file]) == ["Invalid file"]


@pytest.mark.parametrize(
    "kwargs", [{"max_size": 0}, {"max_files": 2}, {"max_files": 0, "multiple": True}]
)
def test_invalid_limits(kwargs):
    with pytest.raises(ValidationError):
        FileField(name="a", label="A", **kwargs)


def test_messages_in_spanish():
    set_locale("es")
    try:
        form = make(max_size=2 * 1024 * 1024, accept=".pdf")
        assert messages(form, DjangoUpload("a.pdf", 2**22, "")) == [
            "El archivo no puede superar los 2 MB"
        ]
        assert messages(form, DjangoUpload("a.exe", 1, "")) == [
            "Tipo de archivo no permitido. Permitidos: .pdf"
        ]
    finally:
        set_locale("en")


@pytest.mark.parametrize(
    "size, expected",
    [
        (1023, "1023 bytes"),
        (1024, "1 KB"),
        (5_000_000, "4.7 MB"),
        (3 * 1024**3, "3 GB"),
    ],
)
def test_format_size(size, expected):
    assert format_size(size) == expected


# --- Otros formatos ---


def test_json_schema():
    form = make(multiple=True, max_files=2, max_size=9, accept="image/png")
    schema = form.export("json_schema")["output"]
    assert schema["properties"]["a"] == {
        "type": "array",
        "items": {
            "type": "string",
            "contentEncoding": "base64",
            "maxLength": 12,
            "contentMediaType": "image/png",
        },
        "maxItems": 2,
        "title": "A",
    }
    for value in ([b64(b"x" * 9)], [b64(b"x" * 10)], [b64(b"x")] * 3):
        is_valid = Draft7Validator(schema).is_valid({"a": value})
        assert is_valid is validate_submission(form, {"a": value})["success"]

    result = from_json_schema(schema)
    assert result.warnings == []
    field = result.form.fields[0]
    assert (field.max_size, field.max_files, field.accept) == (9, 2, "image/png")
    common = make(False, max_size=9).export("json_schema")["output"]
    assert "maxLength" not in common["properties"]["a"]


def test_formjs_warns():
    result = to_formjs(make(multiple=True, max_files=2, max_size=9))
    assert [issue.code for issue in result.warnings] == ["formjs.not_checked"] * 2


def test_fastapi():
    form = Form(
        name="f",
        strict=True,
        content=[
            TextField(name="t", label="T"),
            FileField(name="a", label="A", accept=".pdf", max_size=10),
            FileField(name="b", label="B", multiple=True, max_files=1),
        ],
    )
    app = FastAPI()
    dependency = FormDependency(form)

    @app.post("/", openapi_extra=dependency.openapi_extra)
    async def endpoint(data: dict = Depends(dependency)):
        return (await data["a"].read()).decode()

    api = TestClient(app)
    assert api.post("/", files={"a": ("a.pdf", b"x" * 10)}).json() == "x" * 10
    sent = [("a", ("a.pdf", b"x" * 11)), ("b", ("b", b"x")), ("b", ("c", b"x"))]
    response = api.post("/", files=sent)
    assert response.status_code == 422
    assert [error["loc"][1] for error in response.json()["detail"]] == ["a", "b"]
    assert api.post("/", files={"a": ("a.exe", b"x")}).status_code == 422
    assert "maxLength" not in str(dependency.openapi_extra)

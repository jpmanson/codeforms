"""El esquema y el uiSchema de un formulario para react-jsonschema-form."""

import json

from codeforms import (
    CheckboxField,
    DateTimeField,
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
    VisibilityRule,
    to_rjsf,
)


def options(**labels):
    return [SelectOption(value=value, label=label) for value, label in labels.items()]


def create_claim_form() -> Form:
    return Form(
        name="Reclamo",
        strict=True,
        content=[
            TextField(name="nombre", label="Nombre", required=True, placeholder="Ana"),
            SelectField(
                name="pais",
                label="País",
                required=True,
                options=options(uy="Uruguay", ar="Argentina"),
            ),
            SelectField(
                name="ciudad",
                label="Ciudad",
                required=True,
                options=[],
                dependent_options=DependentOptionsConfig(
                    depends_on="pais",
                    options_map={
                        "uy": options(mvd="Montevideo", sal="Salto"),
                        "ar": options(ros="Rosario", cba="Córdoba"),
                    },
                ),
            ),
            RadioField(
                name="motivo",
                label="Motivo",
                required=True,
                inline=True,
                options=options(demora="Demora", otro="Otro"),
            ),
            TextareaField(
                name="detalle",
                label="Contanos qué pasó",
                required=True,
                rows=4,
                visible_when=[VisibilityRule(field="motivo", value="otro")],
            ),
            DateTimeField(name="fecha", label="Fecha y hora"),
            ObjectListField(
                name="items",
                label="Productos",
                fields=[
                    TextField(name="codigo", label="Código", required=True),
                    NumberField(name="precio", label="Precio", step=0.01),
                ],
            ),
            FileField(name="foto", label="Foto", accept="image/png,image/jpeg"),
            CheckboxField(name="acepto", label="Acepto los términos", required=True),
        ],
    )


if __name__ == "__main__":
    result = to_rjsf(create_claim_form(), locale="es")
    print(json.dumps(result.json_schema, ensure_ascii=False, indent=2))
    print(json.dumps(result.ui_schema, ensure_ascii=False, indent=2))
    for issue in result.warnings:
        print(f"{issue.key}: {issue.message}")

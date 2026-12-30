import json
import re
from enum import Enum
from html import escape as html_escape
from typing import Any, Dict, Optional

from codeforms.fields import (
    CheckboxField,
    CheckboxGroupField,
    ContentField,
    DateField,
    DateTimeField,
    EmailField,
    FieldGroup,
    FileField,
    FormFieldBase,
    FormStep,
    HiddenField,
    ListField,
    NumberField,
    ObjectListField,
    RadioField,
    SelectField,
    TextareaField,
    TextField,
    TimeField,
    UrlField,
    all_options,
    initial_choices,
    initially_checked,
    input_text,
)
from codeforms.forms import Form
from codeforms.i18n import t
from codeforms.schema_conditions import requirements
from codeforms.submission import off_step


class ExportFormat(Enum):
    HTML = "html"
    BOOTSTRAP4 = "html_bootstrap4"
    BOOTSTRAP5 = "html_bootstrap5"
    JSON_SCHEMA = "json_schema"


def html_text(value: Any) -> str:
    """Escapa un valor para usarlo como contenido de texto en el HTML."""
    if value is None:
        return ""
    return html_escape(str(value), quote=False)


def html_attr(value: Any) -> str:
    """Escapa un valor para usarlo dentro de un atributo HTML entrecomillado."""
    if value is None:
        return ""
    return html_escape(str(value), quote=True)


def attrs_to_str(attributes: Dict[str, Any]) -> str:
    """Serializa un diccionario de atributos, escapando los valores.

    Los valores vacios se omiten, igual que antes; el nombre del atributo se
    filtra para que un dato externo no pueda inyectar atributos nuevos.
    """
    parts = []
    for key, value in attributes.items():
        if not value:
            continue
        safe_key = re.sub(r"[^A-Za-z0-9_:.-]", "", str(key))
        if not safe_key:
            continue
        parts.append(f'{safe_key}="{html_attr(value)}"')
    return " ".join(parts)


_JS_RESERVED = {
    "break",
    "case",
    "catch",
    "class",
    "const",
    "continue",
    "debugger",
    "default",
    "delete",
    "do",
    "else",
    "enum",
    "export",
    "extends",
    "false",
    "finally",
    "for",
    "function",
    "if",
    "implements",
    "import",
    "in",
    "instanceof",
    "interface",
    "let",
    "new",
    "null",
    "package",
    "private",
    "protected",
    "public",
    "return",
    "static",
    "super",
    "switch",
    "this",
    "throw",
    "true",
    "try",
    "typeof",
    "var",
    "void",
    "while",
    "with",
    "yield",
}

_SUPPORTED_JS_RULES = ("min", "max", "minlength", "maxlength", "regex")

_VALIDATION_RUNTIME = r"""
        <script>
        (function () {
            var FORM_ID = __FORM_ID__;
            var RULES = __RULES__;
            var FIX_ERRORS = __FIX_ERRORS__;

            // Lee el valor de un campo cubriendo los casos donde .value no
            // alcanza: grupos de radios/checkboxes (form.elements devuelve una
            // coleccion) y selects multiples.
            function collectValue(form, name) {
                var el = form.elements[name];
                if (!el) return null;

                if (!el.tagName) {
                    var values = [];
                    for (var i = 0; i < el.length; i++) {
                        var item = el[i];
                        if (item.type === "checkbox" || item.type === "radio") {
                            if (item.checked) values.push(item.value);
                        } else if (item.value !== "") {
                            values.push(item.value);
                        }
                    }
                    return values;
                }

                if (el.type === "checkbox") {
                    return el.checked ? (el.value || "on") : "";
                }
                if (el.type === "radio") {
                    return el.checked ? el.value : "";
                }
                if (el.tagName === "SELECT" && el.multiple) {
                    var selected = [];
                    for (var j = 0; j < el.options.length; j++) {
                        if (el.options[j].selected) {
                            selected.push(el.options[j].value);
                        }
                    }
                    return selected;
                }
                return el.value;
            }

            function isEmpty(value) {
                if (value === null || value === undefined) return true;
                if (Object.prototype.toString.call(value) === "[object Array]") {
                    return value.length === 0;
                }
                return String(value).replace(/^\s+|\s+$/g, "") === "";
            }

            function validate(form) {
                var errors = [];
                var data = {};

                for (var i = 0; i < RULES.length; i++) {
                    var rule = RULES[i];
                    var value = collectValue(form, rule.name);

                    // El campo no esta en el DOM (paso de wizard sin renderizar,
                    // campo oculto por visible_when): no se valida.
                    if (value === null) continue;

                    if (rule.required && isEmpty(value)) {
                        errors.push(rule.requiredMessage);
                        continue;
                    }

                    if (isEmpty(value)) {
                        data[rule.name] = value;
                        continue;
                    }

                    var isArray =
                        Object.prototype.toString.call(value) === "[object Array]";
                    var text = isArray ? value.join(",") : String(value);
                    var number = parseFloat(text);

                    for (var j = 0; j < rule.checks.length; j++) {
                        var check = rule.checks[j];
                        var failed = false;

                        if (check.type === "min") {
                            failed = !isNaN(number) && number < Number(check.value);
                        } else if (check.type === "max") {
                            failed = !isNaN(number) && number > Number(check.value);
                        } else if (check.type === "minlength") {
                            failed = text.length < Number(check.value);
                        } else if (check.type === "maxlength") {
                            failed = text.length > Number(check.value);
                        } else if (check.type === "regex") {
                            try {
                                failed = !new RegExp(check.value).test(text);
                            } catch (e) {
                                failed = false;
                            }
                        }

                        if (failed) errors.push(check.message);
                    }

                    data[rule.name] = value;
                }

                if (errors.length > 0) {
                    window.alert(FIX_ERRORS + "\n" + errors.join("\n"));
                    return false;
                }

                form.codeformsValidatedData = data;
                return true;
            }

            function attach() {
                var form = document.getElementById(FORM_ID);
                if (!form) return;
                // Evita duplicar el listener si el script se inyecta dos veces.
                if (form.getAttribute("data-codeforms-validation")) return;
                form.setAttribute("data-codeforms-validation", "attached");
                form.addEventListener("submit", function (event) {
                    if (!validate(form)) {
                        event.preventDefault();
                        event.stopPropagation();
                    }
                });
            }

            window.codeformsValidate = window.codeformsValidate || {};
            window.codeformsValidate[FORM_ID] = function () {
                var form = document.getElementById(FORM_ID);
                return form ? validate(form) : false;
            };
__ALIAS__
            if (document.readyState === "loading") {
                document.addEventListener("DOMContentLoaded", attach);
            } else {
                attach();
            }
        })();
        </script>
        """


def js_identifier(name) -> Optional[str]:
    """Devuelve `name` como identificador JS valido, o None si no puede serlo."""
    if not name:
        return None
    identifier = re.sub(r"[^A-Za-z0-9_$]", "_", str(name))
    if not re.match(r"^[A-Za-z_$]", identifier):
        return None
    if identifier in _JS_RESERVED:
        return None
    return identifier


def js_validation_rules(form) -> list:
    """Traduce las reglas de validacion del formulario a datos serializables.

    Se emiten como JSON y las evalua un runtime generico. Antes se generaba una
    linea de codigo por campo (`let {field.name} = ...`), lo que producia JS
    invalido en cuanto un nombre de campo no era un identificador JS valido.
    """
    rules = []
    for field in form.fields:
        checks = [
            {
                "type": rule.type,
                "value": rule.value,
                "message": rule.message
                or t("export.field_required", label=field.label),
            }
            for rule in field.validation_rules
            if rule.type in _SUPPORTED_JS_RULES
        ]

        if not field.required and not checks:
            continue

        rules.append(
            {
                "name": field.name,
                "required": bool(field.required),
                "requiredMessage": t("export.field_required", label=field.label),
                "checks": checks,
            }
        )
    return rules


def generate_validation_code(form, output_format: str, form_id=None) -> str:
    """Genera el codigo de validacion en Javascript.

    Se emite para todos los formatos HTML (plano y Bootstrap 4/5). Antes solo
    se generaba para "html", por lo que ningun consumidor de Bootstrap tenia
    validacion del lado del cliente.
    """
    if output_format not in (
        ExportFormat.HTML.value,
        ExportFormat.BOOTSTRAP4.value,
        ExportFormat.BOOTSTRAP5.value,
    ):
        return ""

    if form.strict:
        from codeforms.strict_export import strict_runtime

        return strict_runtime(form, str(form_id) if form_id else str(form.id))

    rules = js_validation_rules(form)
    if not rules:
        return ""

    # El id del elemento es el que se uso al exportar el HTML; `form.name` no
    # sirve como selector porque no es lo que va en el atributo id.
    element_id = str(form_id) if form_id else str(form.id)

    alias_name = js_identifier(form.name)
    if alias_name:
        # Compatibilidad con la API anterior: validate_<nombre_del_form>(form)
        alias = (
            f"            window.validate_{alias_name} = function (form) {{\n"
            f"                form = form || document.getElementById(FORM_ID);\n"
            f"                return form ? validate(form) : false;\n"
            f"            }};"
        )
    else:
        alias = ""

    return (
        _VALIDATION_RUNTIME.replace("__FORM_ID__", json.dumps(element_id))
        .replace("__RULES__", json.dumps(rules, ensure_ascii=False))
        .replace("__FIX_ERRORS__", json.dumps(t("export.fix_errors")))
        .replace("__ALIAS__", alias)
    )


def field_exporter(field: FormFieldBase, output_format: str, **kwargs) -> str:
    """Exporta un campo individual al formato especificado"""
    if output_format == "html":
        return field_to_html(field, kwargs=kwargs)
    return ""


def group_exporter(group, output_format: str, **kwargs) -> str:
    """Exporta un grupo de campos al formato especificado"""
    if output_format == "html":
        return group_to_html(group, kwargs=kwargs)
    return ""


def step_exporter(step, output_format: str, **kwargs) -> str:
    """Exporta un paso de formulario (wizard) al formato especificado"""
    if output_format in (
        "html",
        ExportFormat.HTML.value,
        ExportFormat.BOOTSTRAP4.value,
        ExportFormat.BOOTSTRAP5.value,
    ):
        actual_kwargs = kwargs.get("kwargs", kwargs)
        actual_kwargs["output_format"] = output_format
        return step_to_html(step, **actual_kwargs)
    return ""


def group_to_html(group, **kwargs) -> str:
    """Genera la representación HTML del grupo de campos usando fieldset y legend"""
    output_format = kwargs.get("output_format", ExportFormat.HTML.value)
    is_bootstrap = output_format in [
        ExportFormat.BOOTSTRAP4.value,
        ExportFormat.BOOTSTRAP5.value,
    ]

    # Clases CSS para el fieldset
    fieldset_class = (
        f"mb-4 {group.css_classes or ''}".strip()
        if is_bootstrap
        else group.css_classes or ""
    )
    legend_class = "h5 mb-3" if is_bootstrap else ""

    # Atributos del fieldset
    fieldset_attrs = {"id": f"group_{group.id}", "class": fieldset_class}

    # Agregar atributos personalizados del grupo
    fieldset_attrs.update(group.attributes)

    # Generar string de atributos
    attrs_str = attrs_to_str(fieldset_attrs)

    # Generar HTML de los campos dentro del grupo
    fields_html = "\n".join(field_to_html(field, **kwargs) for field in group.fields)

    # Generar descripción si existe
    description_html = ""
    if group.description:
        desc_class = "text-muted small mb-3" if is_bootstrap else "group-description"
        description_html = f'<p class="{desc_class}">{html_text(group.description)}</p>'

    # El HTML de los formularios comunes no cambia si no se pide
    if group.description and (kwargs.get("strict") or kwargs.get("accessible")):
        description_id = f"group_{group.id}_description"
        fieldset_attrs.setdefault("aria-describedby", description_id)
        attrs_str = attrs_to_str(fieldset_attrs)
        description_html = description_html.replace(
            "<p ", f'<p id="{description_id}" ', 1
        )

    # Construir el HTML del fieldset
    html = f"<fieldset {attrs_str}>"
    html += f'<legend class="{legend_class}">{html_text(group.title)}</legend>'
    html += description_html
    html += fields_html
    html += "</fieldset>"

    return html


def step_to_html(step, **kwargs) -> str:
    """Genera la representación HTML de un paso del wizard usando <section>.

    Diferente de FieldGroup (que usa <fieldset>) para distinguir semánticamente.
    """
    output_format = kwargs.get("output_format", ExportFormat.HTML.value)
    is_bootstrap = output_format in [
        ExportFormat.BOOTSTRAP4.value,
        ExportFormat.BOOTSTRAP5.value,
    ]

    # Clases CSS para el section
    step_class = (
        f"form-step mb-4 {step.css_classes or ''}".strip()
        if is_bootstrap
        else f"form-step {step.css_classes or ''}".strip()
    )
    title_class = "h4 mb-3" if is_bootstrap else "step-title"

    # Atributos del section
    step_attrs = {
        "id": f"step_{step.id}",
        "class": step_class,
        "data-step": "true",
        "data-validation-mode": step.validation_mode,
        "data-skippable": str(step.skippable).lower(),
    }
    step_attrs.update(step.attributes)

    title_id = ""
    if kwargs.get("strict") or kwargs.get("accessible"):
        title_id = f' id="step_{step.id}_title"'
        step_attrs.setdefault("aria-labelledby", f"step_{step.id}_title")

    attrs_str = attrs_to_str(step_attrs)

    # Generar HTML del contenido (campos y/o grupos)
    content_html_parts = []
    for item in step.content:
        if isinstance(item, FieldGroup):
            content_html_parts.append(group_to_html(item, **kwargs))
        else:
            content_html_parts.append(field_to_html(item, **kwargs))
    content_html = "\n".join(content_html_parts)

    # Descripción opcional
    description_html = ""
    if step.description:
        desc_class = "text-muted mb-3" if is_bootstrap else "step-description"
        description_html = f'<p class="{desc_class}">{html_text(step.description)}</p>'

    html = f"<section {attrs_str}>"
    html += f'<h2 class="{title_class}"{title_id}>{html_text(step.title)}</h2>'
    html += description_html
    html += content_html
    html += "</section>"

    return html


def form_to_html(form: Form, **kwargs) -> str:
    """Genera el HTML completo del formulario"""
    output_format = kwargs.get("output_format", ExportFormat.HTML.value)
    form_class = (
        "needs-validation"
        if output_format
        in [ExportFormat.BOOTSTRAP4.value, ExportFormat.BOOTSTRAP5.value]
        else ""
    )

    # Detectar si es wizard
    is_wizard = any(isinstance(item, FormStep) for item in form.content)
    if is_wizard:
        form_class = f"{form_class} form-wizard".strip()

    attributes = {
        "id": kwargs.get("id") or str(form.id),
        "name": form.name,
        "class": f"{form_class} {form.css_classes or ''}".strip(),
        "enctype": kwargs.get("enctype") or "application/x-www-form-urlencoded",
    }
    if form.action:
        attributes["action"] = form.action
    for name, value in form.attributes.items():
        if name == "class":
            attributes["class"] = f"{attributes['class']} {value}".strip()
        elif name != "id":  # el código de validación busca el formulario por su id
            attributes[name] = value
    if kwargs.get("enctype"):
        attributes["enctype"] = kwargs["enctype"]
    if form.strict:
        kwargs["strict"] = True
        attributes["novalidate"] = "novalidate"  # valida el código generado
    if is_wizard:
        attributes["data-wizard"] = "true"

    attrs_str = attrs_to_str(attributes)

    # Generar HTML para cada elemento del contenido (campos, grupos o steps)
    content_html_parts = []
    for item in form.content:
        if isinstance(item, FormStep):  # Es un FormStep (wizard)
            content_html_parts.append(step_to_html(item, **kwargs))
        elif isinstance(item, FieldGroup):  # Es un FieldGroup
            content_html_parts.append(group_to_html(item, **kwargs))
        else:  # Es un campo individual
            content_html_parts.append(field_to_html(item, **kwargs))

    content_html = "\n".join(content_html_parts)

    if kwargs.get("submit"):
        submit_class = (
            "btn btn-primary"
            if output_format
            in [ExportFormat.BOOTSTRAP4.value, ExportFormat.BOOTSTRAP5.value]
            else ""
        )
        submit_html = f'<button type="submit" class="{submit_class}">{t("export.submit")}</button>'
    else:
        submit_html = ""

    html = f"<form {attrs_str}>"
    html += f"\t{content_html}"
    html += f"\t{submit_html}"
    html += "</form>"
    return html


def _accessible_field(field: FormFieldBase, options: Dict[str, Any]) -> str:
    """El HTML común con la ayuda asociada al campo y las opciones agrupadas."""
    html = field_to_html(field, **{**options, "accessible": False})
    help_id = f"{field.id}_help"
    describedby = ""
    if field.help_text:
        ids = f"{field.attributes.get('aria-describedby', '')} {help_id}".strip()
        describedby = f' aria-describedby="{html_attr(ids)}"'
        start = html.rindex("<small ")
        html = f'{html[:start]}<small id="{help_id}"{html[start + 6 :]}'

    if hasattr(field, "options") and field.field_type_value != "select":
        # El ``for`` de la etiqueta no apunta a ningún control: nombra al grupo
        is_radio = field.field_type_value == "radio"
        css = "radio-group" if is_radio else "checkbox-group"
        role = "radiogroup" if is_radio else "group"
        required = ' aria-required="true"' if is_radio and field.required else ""
        label_id = f"{field.id}_label"
        html = html.replace(f' for="{field.id}">', f' id="{label_id}">', 1)
        html = html.replace("<label ", "<div ", 1).replace("</label>", "</div>", 1)
        return html.replace(
            f'<div class="{css}">',
            f'<div class="{css}" role="{role}" aria-labelledby="{label_id}"'
            f"{describedby}{required}>",
            1,
        )
    control = f' id="{field.id}"'
    if describedby:
        own = field.attributes.get("aria-describedby")
        if own:
            html = html.replace(f' aria-describedby="{html_attr(own)}"', "", 1)
        html = html.replace(control, f"{control}{describedby}", 1)
    return html


def field_to_html(field: FormFieldBase, **kwargs) -> str:
    """Genera la representación HTML del campo"""
    output_format = kwargs.get("output_format", ExportFormat.HTML.value)
    is_bootstrap = output_format in [
        ExportFormat.BOOTSTRAP4.value,
        ExportFormat.BOOTSTRAP5.value,
    ]

    # Clases base para Bootstrap 4/5
    if is_bootstrap:
        base_input_class = "form-control"
        form_group_class = (
            "mb-3" if output_format == ExportFormat.BOOTSTRAP5.value else "form-group"
        )
        help_text_class = "form-text"  # Bootstrap 5 removed text-muted
    else:
        base_input_class = ""
        form_group_class = "form-field"
        help_text_class = "help-text"

    if field.field_type_value == "content" or (
        kwargs.get("strict") and field.field_type_value != "hidden"
    ):
        from codeforms.strict_export import strict_field_to_html

        return strict_field_to_html(field, output_format)

    if kwargs.get("accessible") and field.field_type_value != "hidden":
        return _accessible_field(field, kwargs)

    # Un campo oculto no lleva label, clases de presentacion ni wrapper: el
    # <div class="form-group"> reservaba espacio vertical visible por cada
    # hidden del formulario.
    if field.field_type_value == "hidden":
        hidden_attrs = {
            "id": str(field.id),
            "name": field.name,
            "type": "hidden",
        }
        hidden_value = field.default_value
        if hidden_value is None:
            hidden_value = getattr(field, "value", None)
        if hidden_value is not None:
            hidden_attrs["value"] = str(hidden_value)
        hidden_attrs.update(field.attributes)
        attrs_str = attrs_to_str(hidden_attrs)
        return f"<input {attrs_str}>"

    skip_label = ["hidden"]

    label_html = ""
    if field.field_type_value not in skip_label:
        label_class = "form-label" if is_bootstrap else ""
        label_html = (
            f'<label class="{label_class}" for="{field.id}">'
            f"{html_text(field.label)}</label>"
        )

    help_html = (
        f'<small class="{help_text_class}">{html_text(field.help_text)}</small>'
        if field.help_text
        else ""
    )

    # Manejar campos SELECT de manera especial
    if field.field_type_value == "select":
        select_attrs = {
            "id": str(field.id),
            "name": field.name,
            "class": f"{base_input_class} {field.css_classes or ''}".strip(),
        }

        if field.required:
            select_attrs["required"] = "required"

        if hasattr(field, "multiple") and field.multiple:
            select_attrs["multiple"] = "multiple"

        # Agregar atributos personalizados
        select_attrs.update(field.attributes)

        attrs_str = attrs_to_str(select_attrs)

        # Generar opciones
        options_html = ""
        if hasattr(field, "options"):
            chosen = initial_choices(field)
            for option in field.options:
                selected = 'selected="selected"' if option.value in chosen else ""
                options_html += (
                    f'<option value="{html_attr(option.value)}" {selected}>'
                    f"{html_text(option.label)}</option>"
                )

        input_html = f"<select {attrs_str}>{options_html}</select>"

    # Manejar campos RADIO de manera especial
    elif field.field_type_value == "radio":
        radio_html_parts = []
        if hasattr(field, "options"):
            chosen = initial_choices(field)
            for option in field.options:
                radio_attrs = {
                    "id": f"{field.id}_{option.value}",
                    "name": field.name,
                    "type": "radio",
                    "value": option.value,
                    "class": field.css_classes or "",
                }

                if option.value in chosen:
                    radio_attrs["checked"] = "checked"

                if field.required:
                    radio_attrs["required"] = "required"

                attrs_str = attrs_to_str(radio_attrs)
                radio_label = (
                    f'<label for="{html_attr(f"{field.id}_{option.value}")}">'
                    f"{html_text(option.label)}</label>"
                )
                radio_html_parts.append(f"<input {attrs_str}>{radio_label}")

        input_html = '<div class="radio-group">' + "".join(radio_html_parts) + "</div>"

    # Manejar campos CHECKBOX con opciones múltiples
    elif field.field_type_value == "checkbox" and hasattr(field, "options"):
        checkbox_html_parts = []
        chosen = initial_choices(field)
        for option in field.options:
            checkbox_attrs = {
                "id": f"{field.id}_{option.value}",
                "name": field.name,
                "type": "checkbox",
                "value": option.value,
                "class": field.css_classes or "",
            }

            if option.value in chosen:
                checkbox_attrs["checked"] = "checked"

            # Con más de una, el navegador obligaría a marcarlas todas: que haya alguna
            # lo controlan el JavaScript y el servidor
            if field.required and len(field.options) == 1:
                checkbox_attrs["required"] = "required"

            attrs_str = attrs_to_str(checkbox_attrs)
            checkbox_label = (
                f'<label for="{html_attr(f"{field.id}_{option.value}")}">'
                f"{html_text(option.label)}</label>"
            )
            checkbox_html_parts.append(f"<input {attrs_str}>{checkbox_label}")

        input_html = (
            '<div class="checkbox-group">' + "".join(checkbox_html_parts) + "</div>"
        )

    # Manejar campos TEXTAREA de manera especial
    # Un textarea no es un <input>: necesita etiqueta propia y el valor va como
    # contenido, no como atributo. Renderizarlo como <input type="textarea">
    # produce un campo de una sola linea (el navegador lo degrada a type="text"),
    # perdiendo el salto de linea y disparando el submit implicito con Enter.
    elif field.field_type_value == "textarea":
        textarea_attrs = {
            "id": str(field.id),
            "name": field.name,
            "class": f"{base_input_class} {field.css_classes or ''}".strip(),
            "placeholder": field.placeholder or "",
        }

        for attr_name in ("rows", "cols", "minlength", "maxlength"):
            attr_value = getattr(field, attr_name, None)
            if attr_value is not None:
                textarea_attrs[attr_name] = str(attr_value)

        if field.required:
            textarea_attrs["required"] = "required"

        if field.readonly:
            textarea_attrs["readonly"] = "readonly"

        # Agregar atributos personalizados
        textarea_attrs.update(field.attributes)

        attrs_str = attrs_to_str(textarea_attrs)

        # El contenido se escapa: un valor con "</textarea>" romperia el markup
        content = field.default_value
        if content is None:
            content = getattr(field, "value", None)
        content_html = html_escape(str(content), quote=False) if content else ""

        input_html = f"<textarea {attrs_str}>{content_html}</textarea>"

    # Manejar campos normales (input)
    else:
        attributes = {
            "id": str(field.id),
            "name": field.name,
            "type": field.field_type_value,
            "class": f"{base_input_class} {field.css_classes or ''}".strip(),
            "placeholder": field.placeholder or "",
        }

        if hasattr(field, "value"):
            attributes["value"] = field.value

        if field.required:
            attributes["required"] = "required"

        if field.readonly:
            attributes["readonly"] = "readonly"

        # El valor inicial de una casilla es si está marcada, no lo que envía
        if field.field_type_value == "checkbox":
            if initially_checked(field):
                attributes["checked"] = "checked"
        elif field.default_value is not None:
            attributes["value"] = input_text(field.default_value)

        # Agregar atributos personalizados
        attributes.update(field.attributes)

        # Convertir atributos a string
        attrs_str = attrs_to_str(attributes)
        input_html = f"<input {attrs_str}>"

    return (
        f"""<div class="{form_group_class}">{label_html}{input_html}{help_html}</div>"""
    )


def exporter(form: Form, output_format: str, **kwargs) -> dict:
    export_result = {"format": output_format}

    if output_format == ExportFormat.JSON_SCHEMA.value:
        export_result["output"] = form_to_json_schema(form)
    elif output_format in [fmt.value for fmt in ExportFormat]:
        actual_kwargs = kwargs.get("kwargs", kwargs)
        actual_kwargs["output_format"] = output_format
        export_result["output"] = form_to_html(form, **actual_kwargs)
        export_result["javascript_validation_code"] = generate_validation_code(
            form, output_format, form_id=actual_kwargs.get("id")
        )

    return export_result


_LIST_ITEM_TYPE_MAP: Dict[str, str] = {
    "text": "string",
    "number": "number",
    "email": "string",
    "url": "string",
    "date": "string",
}


def _object_list_item_schema(field: ObjectListField, strict: bool) -> Dict[str, Any]:
    properties: Dict[str, Any] = {}

    for subfield in field.fields:
        if isinstance(subfield, ContentField):
            continue
        properties[subfield.name] = _field_to_json_schema_property(subfield, strict)

    return {
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
        **requirements(field.fields, strict),
    }


_RULE_KEYWORDS = {
    "string": {"regex": "pattern", "minlength": "minLength", "maxlength": "maxLength"},
    "number": {
        "min": "minimum",
        "max": "maximum",
        "gt": "exclusiveMinimum",
        "lt": "exclusiveMaximum",
    },
}


def _add_strict_rules(prop: Dict[str, Any], field: FormFieldBase) -> None:
    """Reglas que solo controla un formulario estricto."""
    keywords = _RULE_KEYWORDS.get(prop["type"], {})
    for rule in field.validation_rules:
        if rule.type in keywords:
            prop.setdefault(keywords[rule.type], rule.value)
    if isinstance(field, FileField):
        item = prop["items"] if field.multiple else prop
        if field.max_size is not None:  # cada 3 bytes son 4 letras en base64
            item["maxLength"] = -(-field.max_size // 3) * 4
        if field.max_files is not None:
            prop["maxItems"] = field.max_files
        if re.fullmatch(r"[\w.+-]+/[\w.+-]+", field.accept or ""):
            item["contentMediaType"] = field.accept
    # Oculta, la casilla no se controla: ahí puede valer False
    if prop["type"] == "boolean" and field.required and not field.visible_when:
        prop["const"] = True


def _field_to_json_schema_property(
    field: FormFieldBase, strict: bool = False
) -> Dict[str, Any]:
    """Convert a single form field to a JSON Schema property definition."""
    prop: Dict[str, Any] = {}

    if isinstance(field, SelectField):
        enum_values = [opt.value for opt in all_options(field)]
        if field.multiple:
            prop["type"] = "array"
            prop["items"] = {"type": "string", "enum": enum_values}
            prop["uniqueItems"] = True
            if field.min_selected is not None:
                prop["minItems"] = field.min_selected
            if field.max_selected is not None:
                prop["maxItems"] = field.max_selected
        else:
            prop["type"] = "string"
            prop["enum"] = enum_values

    elif isinstance(field, RadioField):
        prop["type"] = "string"
        prop["enum"] = [opt.value for opt in all_options(field)]

    elif isinstance(field, CheckboxGroupField):
        prop["type"] = "array"
        prop["items"] = {
            "type": "string",
            "enum": [opt.value for opt in all_options(field)],
        }
        prop["uniqueItems"] = True

    elif isinstance(field, CheckboxField):
        prop["type"] = "boolean"

    elif isinstance(field, EmailField):
        prop["type"] = "string"
        prop["format"] = "email"

    elif isinstance(field, NumberField):
        prop["type"] = "number"
        if field.min_value is not None:
            prop["minimum"] = field.min_value
        if field.max_value is not None:
            prop["maximum"] = field.max_value
        # Los pasos se cuentan desde min_value, y multipleOf siempre desde cero: si no
        # coinciden rechazaría valores válidos, y el paso lo controla el servidor
        if field.step and field.step > 0 and not off_step(field, 0):
            prop["multipleOf"] = field.step

    elif isinstance(field, DateField):
        prop["type"] = "string"
        prop["format"] = "date"

    elif isinstance(field, DateTimeField):
        prop["type"] = "string"
        prop["format"] = "date-time"

    elif isinstance(field, TimeField):
        prop["type"] = "string"
        prop["format"] = "time"

    elif isinstance(field, FileField):
        if field.multiple:
            prop["type"] = "array"
            prop["items"] = {"type": "string", "contentEncoding": "base64"}
        else:
            prop["type"] = "string"
            prop["contentEncoding"] = "base64"

    elif isinstance(field, HiddenField):
        prop["type"] = "string"

    elif isinstance(field, UrlField):
        prop["type"] = "string"
        prop["format"] = "uri"
        if field.minlength is not None:
            prop["minLength"] = field.minlength
        if field.maxlength is not None:
            prop["maxLength"] = field.maxlength

    elif isinstance(field, TextareaField):
        prop["type"] = "string"
        if field.minlength is not None:
            prop["minLength"] = field.minlength
        if field.maxlength is not None:
            prop["maxLength"] = field.maxlength

    elif isinstance(field, ListField):
        item_type = _LIST_ITEM_TYPE_MAP.get(field.item_type, "string")
        prop["type"] = "array"
        prop["items"] = {"type": item_type}
        if field.min_items is not None:
            prop["minItems"] = field.min_items
        if field.max_items is not None:
            prop["maxItems"] = field.max_items

    elif isinstance(field, ObjectListField):
        prop["type"] = "array"
        prop["items"] = _object_list_item_schema(field, strict)
        if field.min_items is not None:
            prop["minItems"] = field.min_items
        if field.max_items is not None:
            prop["maxItems"] = field.max_items

    elif isinstance(field, TextField):
        prop["type"] = "string"
        if field.minlength is not None:
            prop["minLength"] = field.minlength
        if field.maxlength is not None:
            prop["maxLength"] = field.maxlength
        if field.pattern is not None:
            prop["pattern"] = field.pattern

    else:
        prop["type"] = "string"

    if strict:
        _add_strict_rules(prop, field)
    if field.label:
        prop["title"] = field.label
    if field.help_text:
        prop["description"] = field.help_text
    if field.default_value is not None:
        prop["default"] = field.default_value
    if field.readonly:
        prop["readOnly"] = True

    return prop


def form_to_json_schema(form: Form) -> Dict[str, Any]:
    """Convert a Form definition to a JSON Schema (draft-07) object.

    All fields (including those inside FieldGroups and FormSteps) are
    flattened into a single ``properties`` mapping via ``form.fields``.
    A required field with ``visible_when`` is only required, through ``if``/``then``,
    when it is visible.

    Returns:
        A Python dict representing the JSON Schema.
    """
    properties: Dict[str, Any] = {}

    for field in form.fields:
        if isinstance(field, ContentField):
            continue
        properties[field.name] = _field_to_json_schema_property(field, form.strict)

    return {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "type": "object",
        "title": form.name,
        "properties": properties,
        "additionalProperties": False,
        **requirements(form.fields, form.strict),
    }

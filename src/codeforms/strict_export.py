"""HTML y JavaScript de los formularios con ``strict=True``.

A diferencia de la exportación común, dibuja las listas de objetos, los textos fijos y las
ayudas junto a cada campo, muestra u oculta campos según ``visible_when`` y valida en el
navegador lo mismo que ``validate_submission`` en el servidor.
"""

import json
import re
from pathlib import Path
from typing import Any, Dict, List

from codeforms.export import ExportFormat, attrs_to_str, html_attr, html_text
from codeforms.fields import (
    FormFieldBase,
    SelectField,
    all_options,
    initial_choices,
    initially_checked,
    input_text,
)
from codeforms.files import accept_tokens, format_size
from codeforms.i18n import t
from codeforms.submission import (
    comparison_message,
    format_number,
    is_empty,
    is_multiple,
    step_message,
)


def _to_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=input_text)


def strict_field_to_html(field: FormFieldBase, output_format: str) -> str:
    kind = field.field_type_value
    wrapper = {
        ExportFormat.BOOTSTRAP4.value: "form-group",
        ExportFormat.BOOTSTRAP5.value: "mb-3",
    }.get(output_format, "form-field")
    css = f"{wrapper} {field.css_classes or ''}".strip()
    opening = f'<div class="{html_attr(css)}" data-cf-field="{html_attr(field.name)}">'
    if kind == "content":
        return f"{opening}{markdown_to_html(field.content)}</div>"

    is_bs5 = output_format == ExportFormat.BOOTSTRAP5.value
    label = html_text(field.label or field.name)
    is_choice = kind == "radio" or (kind == "checkbox" and is_multiple(field))
    if field.required and not field.readonly:
        # Un ``group`` no admite ``aria-required``: ahí se lee el asterisco
        is_group = kind == "object-list" or (kind == "checkbox" and is_choice)
        hidden = "" if is_group else ' aria-hidden="true"'
        label += f' <span class="text-danger"{hidden}>*</span>'
    help_html = (
        f'<small class="form-text text-muted" id="{field.id}_help">'
        f"{html_text(field.help_text)}</small>"
        if field.help_text
        else ""
    )
    error_html = (
        f'<div class="cf-error text-danger small" id="{field.id}_error" hidden></div>'
    )
    label_css = "form-label" if is_bs5 else ""

    if kind == "checkbox" and not is_multiple(field):
        checked = initially_checked(field)
        body = _choice("checkbox", field, str(field.id), field.value, label, checked)
    elif is_choice:
        chosen = initial_choices(field)
        choices = "".join(
            _choice(
                kind,
                field,
                f"{field.id}_{index}",
                option.value,
                html_text(option.label),
                option.value in chosen,
            )
            for index, option in enumerate(all_options(field))
        )
        body = (
            f'<div class="{label_css}" id="{field.id}_label">{label}</div>'
            f"<div {_group_attributes(field, kind)}>{choices}</div>"
        )
    elif kind == "object-list":
        body = (
            f'<div class="{label_css}" id="{field.id}_label">{label}</div>'
            f"{_object_list(field, is_bs5)}"
        )
    else:
        body = (
            f'<label class="{label_css}" for="{field.id}">{label}</label>'
            f"{_control(field, is_bs5)}"
        )
    return f"{opening}{body}{help_html}{error_html}</div>"


def _described_by(field: FormFieldBase) -> str:
    """La ayuda y el error, para que se lean al llegar al campo."""
    ids = [field.attributes.get("aria-describedby"), f"{field.id}_error"]
    if field.help_text:
        ids.insert(1, f"{field.id}_help")
    return " ".join(item for item in ids if item)


def _group_attributes(field: FormFieldBase, kind: str) -> str:
    is_radio = kind == "radio"
    is_required = is_radio and field.required and not field.readonly
    return attrs_to_str(
        {
            "role": "radiogroup" if is_radio else "group",
            "aria-labelledby": f"{field.id}_label",
            "aria-describedby": _described_by(field),
            "aria-required": "true" if is_required else "",
        }
    )


def _choice(
    kind: str, field: FormFieldBase, html_id: str, value: str, label: str, checked: bool
) -> str:
    attributes = {
        "id": html_id,
        "name": field.name,
        "type": kind,
        "value": value,
        "class": "form-check-input",
        "checked": "checked" if checked else "",
        "disabled": "disabled" if field.readonly else "",
    }
    if kind == "checkbox" and not is_multiple(field):
        attributes["aria-describedby"] = _described_by(field)
        if field.required and not field.readonly:
            attributes["aria-required"] = "true"
    return (
        f'<div class="form-check"><input {attrs_to_str(attributes)}>'
        f'<label class="form-check-label" for="{html_attr(html_id)}">{label}</label></div>'
    )


def _control(field: FormFieldBase, is_bs5: bool) -> str:
    kind = field.field_type_value
    attributes: Dict[str, Any] = {
        "id": str(field.id),
        "name": field.name,
        "class": "form-control",
        "placeholder": field.placeholder,
        "aria-required": "true" if field.required and not field.readonly else "",
    }
    # Los demás atributos (store_to, load_from...) son del servidor
    attributes.update(
        {
            k: v
            for k, v in field.attributes.items()
            if k.startswith(("data-", "aria-")) or k in ("autocomplete", "inputmode")
        }
    )
    attributes["aria-describedby"] = _described_by(field)
    if kind == "select":
        if is_bs5:
            attributes["class"] = "form-select"
        attributes["multiple"] = "multiple" if field.multiple else ""
        attributes["disabled"] = "disabled" if field.readonly else ""
        # El JavaScript deja las que corresponden según el otro campo
        every_option = all_options(field)
        chosen = initial_choices(field)
        options = [
            f'<option value="{html_attr(option.value)}"'
            f"{' selected' if option.value in chosen else ''}>{html_text(option.label)}</option>"
            for option in every_option
        ]
        # Sin esto el navegador deja elegida la primera opción sin que nadie la elija
        has_blank = any(option.value == "" for option in every_option)
        has_choice = any(option.value in chosen for option in every_option)
        # Si las opciones cambian, la elegida puede desaparecer: siempre lleva una vacía
        needs_blank = field.dependent_options is not None or not has_choice
        if not field.multiple and not has_blank and needs_blank:
            placeholder = field.placeholder or t("export.select_placeholder")
            selected = "" if has_choice else " selected"
            options.insert(
                0, f'<option value=""{selected}>{html_text(placeholder)}</option>'
            )
        return f"<select {attrs_to_str(attributes)}>{''.join(options)}</select>"

    attributes["readonly"] = "readonly" if field.readonly else ""
    for name in ("minlength", "maxlength", "rows", "cols", "accept"):
        value = getattr(field, name, None)
        attributes[name] = "" if value is None else str(value)
    value = field.default_value
    if isinstance(value, (list, dict)):
        value = _to_json(value)
    text = "" if value is None else input_text(value)

    if kind == "textarea":
        return f"<textarea {attrs_to_str(attributes)}>{html_text(text)}</textarea>"
    if kind == "number":
        attributes["step"] = "any" if field.step is None else format_number(field.step)
        if field.min_value is not None:
            attributes["min"] = format_number(field.min_value)
        if field.max_value is not None:
            attributes["max"] = format_number(field.max_value)
    elif kind == "date":
        attributes["min"] = str(field.min_date or "")
        attributes["max"] = str(field.max_date or "")
    elif kind == "file":
        attributes["multiple"] = "multiple" if field.multiple else ""
    attributes["type"] = "text" if kind == "list" else kind
    attributes["value"] = text
    return f"<input {attrs_to_str(attributes)}>"


def _object_list(field: FormFieldBase, is_bs5: bool) -> str:
    """Las filas las arma el JavaScript; se envían como JSON en un campo oculto."""
    value = field.default_value
    if is_empty(value):
        value = [{} for _ in range(field.min_items or 0)]
    if not isinstance(value, str):
        value = _to_json(value)
    cells = []
    for sub in field.fields:
        if sub.field_type_value == "content":
            cells.append(
                f'<div class="col-12" data-cf-cell="{html_attr(sub.name)}">'
                f"{markdown_to_html(sub.content)}</div>"
            )
            continue
        if sub.field_type_value in ("radio", "checkbox") and hasattr(sub, "options"):
            # Dentro de una fila, una lista desplegable ocupa menos y no comparte nombre
            multiple = is_multiple(sub)
            sub = SelectField(
                **sub.model_dump(
                    include={
                        "id",
                        "name",
                        "label",
                        "required",
                        "readonly",
                        "default_value",
                        "dependent_options",
                    }
                ),
                options=sub.options,
                multiple=multiple,
            )
        mark = (
            ' <span class="text-danger" aria-hidden="true">*</span>'
            if sub.required
            else ""
        )
        if sub.field_type_value == "checkbox":
            control = _choice(
                "checkbox",
                sub,
                str(sub.id),
                sub.value,
                html_text(sub.label or sub.name) + mark,
                initially_checked(sub),
            )
        else:
            control = (
                f'<label for="{sub.id}">{html_text(sub.label or sub.name)}{mark}</label>'
                f"{_control(sub, is_bs5)}"
            )
        control = control.replace(
            f'name="{html_attr(sub.name)}"', f'data-cf-sub="{html_attr(sub.name)}"', 1
        )
        # El error de una lista es uno solo, y lo asocia el JavaScript
        control = control.replace(
            f' aria-describedby="{html_attr(_described_by(sub))}"', "", 1
        )
        cells.append(
            f'<div class="col" data-cf-cell="{html_attr(sub.name)}">{control}</div>'
        )
    remove = (
        ""
        if field.readonly
        else '<div class="col-auto"><button type="button" class="btn btn-sm '
        f'btn-outline-danger" data-cf-remove>{html_text(t("export.remove_row"))}</button></div>'
    )
    add = (
        ""
        if field.readonly
        else '<button type="button" class="btn btn-sm btn-outline-secondary" data-cf-add>'
        f"{html_text(t('export.add_row'))}</button>"
    )
    row_css = "row align-items-end mb-2"
    return (
        f"<div data-cf-list {_group_attributes(field, 'object-list')}>"
        f'<input type="hidden" name="{html_attr(field.name)}" '
        f'value="{html_attr(value)}"><div data-cf-rows></div>'
        f'<template><div class="{row_css}" data-cf-row role="group">{"".join(cells)}{remove}</div></template>'
        f"{add}</div>"
    )


def markdown_to_html(source: str) -> str:
    """Markdown mínimo. Todo se escapa antes de dar formato."""
    blocks: List[str] = []
    items: List[str] = []
    paragraph: List[str] = []

    def flush() -> None:
        if paragraph:
            blocks.append(f"<p>{'<br>'.join(paragraph)}</p>")
            paragraph.clear()
        if items:
            blocks.append("<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>")
            items.clear()

    for line in source.splitlines():
        line = line.strip()
        heading = re.match(r"(#{1,6})\s+(.*)", line)
        bullet = re.match(r"[-*]\s+(.*)", line)
        if heading:
            flush()
            level = min(len(heading.group(1)) + 2, 6)  # la página ya tiene h1 y h2
            blocks.append(f"<h{level}>{_inline(heading.group(2))}</h{level}>")
        elif re.fullmatch(r"-{3,}|\*{3,}", line):
            flush()
            blocks.append("<hr>")
        elif bullet:
            if paragraph:
                flush()
            items.append(_inline(bullet.group(1)))
        elif not line:
            flush()
        else:
            if items:
                flush()
            paragraph.append(_inline(line))
    flush()
    return "".join(blocks)


def _inline(text: str) -> str:
    text = html_attr(text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    return re.sub(
        r"\[([^\]]+)\]\((https?://[^\s)]+)\)",
        r'<a href="\2" target="_blank" rel="noopener noreferrer">\1</a>',
        text,
    )


def strict_runtime(form: Any, element_id: str) -> str:
    """El script que muestra y oculta campos, maneja las listas y valida."""
    config = {
        "id": element_id,
        "fields": _field_configs(form.fields),
        "messages": {
            "email": t("email.invalid"),
            "url": t("url.invalid_scheme"),
            "number": t("number.invalid"),
            "row": t("export.row", number="{number}"),
            "summary": t("export.error_summary", count="{count}"),
        },
    }
    # "<" escapado: un texto con "</script>" cerraría el bloque
    payload = json.dumps(config, ensure_ascii=False).replace("<", "\\u003c")
    code = Path(__file__).with_name("strict_runtime.js").read_text(encoding="utf-8")
    return f"<script>\n({code.strip()})({payload});\n</script>"


def _field_configs(fields: List[FormFieldBase]) -> List[Dict[str, Any]]:
    by_name = {field.name: field for field in fields}
    configs = []
    for field in fields:
        config = _field_config(field)
        config["comparisons"] = [
            {
                "field": rule.field,
                "operator": rule.operator,
                "message": comparison_message(field, rule, by_name[rule.field]),
            }
            for rule in field.compare_with or []
        ]
        configs.append(config)
    return configs


def _field_config(field: FormFieldBase) -> Dict[str, Any]:
    kind = field.field_type_value
    label = field.label or field.name
    checks = [
        {"type": rule.type, "value": rule.value, "message": rule.message}
        for rule in field.validation_rules
        if rule.type in ("min", "max", "gt", "lt", "minlength", "maxlength", "regex")
    ]

    def add(attribute: str, check: str, key: str, name: str) -> None:
        value = getattr(field, attribute, None)
        if value is not None:
            shown = format_number(value) if isinstance(value, float) else value
            value = value if isinstance(value, (int, float)) else str(value)
            message = t(key, **{name: shown})
            checks.append({"type": check, "value": value, "message": message})

    add("minlength", "minlength", "text.minlength", "min")
    add("maxlength", "maxlength", "text.maxlength", "max")
    add("min_value", "min", "number.min_value", "min")
    add("max_value", "max", "number.max_value", "max")
    add("min_date", "mindate", "date.min_date", "min")
    add("max_date", "maxdate", "date.max_date", "max")
    add("min_selected", "mincount", "select.min_selected", "min")
    add("max_selected", "maxcount", "select.max_selected", "max")
    add("min_items", "mincount", "list.min_items", "min")
    add("max_items", "maxcount", "list.max_items", "max")
    if getattr(field, "step", None):
        checks.append(
            {
                "type": "step",
                "value": field.step,
                "base": field.min_value or 0,
                "message": step_message(field),
            }
        )
    pattern = getattr(field, "pattern", None)
    if pattern:
        checks.append(
            {
                "type": "regex",
                "value": f"^(?:{pattern})",
                "message": t("text.pattern_mismatch"),
            }
        )
    config = {
        "name": field.name,
        "type": kind,
        "multiple": is_multiple(field),
        "required": field.required,
        "readonly": field.readonly,
        "requiredMessage": t("field.required_named", name=label),
        "checks": checks,
        "visibleWhen": [rule.model_dump() for rule in field.visible_when or []],
    }
    if kind == "file":
        config["files"] = {
            "accept": accept_tokens(field.accept),
            "maxSize": field.max_size,
            "maxFiles": field.max_files,
            "messages": {
                "accept": t("file.accept", accept=field.accept),
                "maxSize": t("file.max_size", max=format_size(field.max_size or 0)),
                "maxFiles": t("file.max_files", max=field.max_files),
            },
        }
    if field.dependent_options and hasattr(field, "options"):
        config["dependsOn"] = field.dependent_options.depends_on
        config["optionsMap"] = {
            key: [{"value": o.value, "label": o.label} for o in options]
            for key, options in field.dependent_options.options_map.items()
        }
    if kind == "object-list":
        config["fields"] = _field_configs(field.fields)
    return config

"""Vista de solo lectura de los datos cargados con un formulario: comprobantes, aprobaciones.

    form.view(data, output_format="html_bootstrap5")

No inventa ni disimula datos: un campo sin valor sale vacío, aunque tenga
``default_value``, y un valor que no se entiende se muestra como está.
"""

from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, Callable, Dict, List, Mapping, Optional

from codeforms.export import ExportFormat, html_attr, html_text
from codeforms.fields import (
    FieldGroup,
    FormFieldBase,
    FormStep,
    all_options,
    initial_choices,
    initially_checked,
    input_text,
)
from codeforms.files import file_name, file_size, format_size, is_file
from codeforms.forms import Form, evaluate_visibility
from codeforms.i18n import t
from codeforms.strict_export import markdown_to_html
from codeforms.submission import (
    _Invalid,
    _parse,
    _visible_fields,
    is_empty,
    is_multiple,
)

Formatters = Mapping[str, Callable[[Any], Any]]

_FORMATS = (
    ExportFormat.HTML.value,
    ExportFormat.BOOTSTRAP4.value,
    ExportFormat.BOOTSTRAP5.value,
)
_DASH = "—"
_MAX_FILE_TEXT = 255  # más largo es el contenido del archivo, no su nombre


def form_to_view(
    form: Form,
    data: Mapping[str, Any],
    output_format: str = "html",
    show_empty: bool = True,
    respect_visibility: bool = True,
    formatters: Optional[Formatters] = None,
) -> str:
    """HTML con los datos, sin controles. Ver ``Form.view``."""
    if output_format not in _FORMATS:
        raise ValueError(f"Unsupported view format: {output_format}")
    view = _View(form, output_format, show_empty, respect_visibility, formatters or {})
    return view.render(data)


class _View:
    def __init__(
        self,
        form: Form,
        output_format: str,
        show_empty: bool,
        respect_visibility: bool,
        formatters: Formatters,
    ):
        self.form = form
        self.is_plain = output_format == ExportFormat.HTML.value
        self.show_empty = show_empty
        self.respect_visibility = respect_visibility
        self.formatters = formatters

    def css(self, classes: str) -> str:
        return "" if self.is_plain else f' class="{classes}"'

    def render(self, data: Mapping[str, Any]) -> str:
        fields = self.form.fields
        values = self._values(fields, data)
        names = self._shown(fields, data, values)
        return f'<div class="cf-view">{self._content(self.form.content, values, names, 2)}</div>'

    def _values(
        self, fields: List[FormFieldBase], data: Mapping[str, Any]
    ) -> Dict[str, Any]:
        """Los datos con el tipo de cada campo, o como están si no se entienden."""
        values = {}
        for field in fields:
            raw = data.get(field.name)
            if raw is None and field.readonly:
                raw = _initial(field)  # muestra un dato: nunca vuelve con los enviados
            kind = field.field_type_value
            if raw is None and kind == "checkbox" and self.form.strict:
                # Validada vale siempre sí o no: si falta, no se sabe
                values[field.name] = [] if is_multiple(field) else None
                continue
            if hasattr(raw, "isoformat"):
                raw = input_text(raw)
            try:
                value = _parse(field, raw)
            except _Invalid:
                value = raw
            values[field.name] = raw if isinstance(raw, Decimal) else value
        return values

    def _shown(
        self,
        fields: List[FormFieldBase],
        data: Mapping[str, Any],
        values: Dict[str, Any],
    ) -> set:
        if not self.respect_visibility:
            shown = fields
        elif self.form.strict:
            shown = _visible_fields(fields, values)
        else:  # como la validación de un formulario común
            shown = [
                field for field in fields if evaluate_visibility(field, dict(data))
            ]
        return {field.name for field in shown if field.field_type_value != "hidden"}

    def _content(
        self, items: List[Any], values: Dict[str, Any], names: set, level: int
    ) -> str:
        blocks: List[str] = []
        rows: List[str] = []

        def flush() -> None:
            if rows:
                blocks.append(f"<dl{self.css('row')}>{''.join(rows)}</dl>")
                rows.clear()

        for item in items:
            if isinstance(item, (FormStep, FieldGroup)):
                inner = item.content if isinstance(item, FormStep) else item.fields
                body = self._content(inner, values, names, level + 1)
                if body:
                    flush()
                    blocks.append(_section(item, body, level))
            elif item.name not in names:
                continue
            elif item.field_type_value == "content":
                flush()
                blocks.append(markdown_to_html(item.content))
            else:
                value = self._value(item, values[item.name], item.name)
                if value or self.show_empty:
                    label = html_text(item.label or item.name)
                    rows.append(
                        f"<dt{self.css('col-sm-4')}>{label}</dt>"
                        f"<dd{self.css('col-sm-8')}>{value or _DASH}</dd>"
                    )
        flush()
        return "".join(blocks)

    def _value(self, field: FormFieldBase, value: Any, path: str) -> str:
        """El HTML de un valor; vacío si no tiene."""
        if is_empty(value):
            return ""
        if path in self.formatters:
            return _lines(self.formatters[path](value))
        kind = field.field_type_value
        if kind == "object-list" and isinstance(value, list):
            return self._table(field, value, path)
        if kind == "file":
            return _join([_file(item) for item in _as_list(value)])
        if hasattr(field, "options"):
            labels = {option.value: option.label for option in all_options(field)}
            return _join([_lines(labels.get(str(v), v)) for v in _as_list(value)])
        if isinstance(value, list):
            return _join([_lines(_text(item)) for item in value])
        if kind == "url":
            return _link(value)
        return _lines(_date(kind, value) or _text(value))

    def _table(self, field: FormFieldBase, rows: List[Any], path: str) -> str:
        columns = [
            sub
            for sub in field.fields
            if sub.field_type_value not in ("content", "hidden")
        ]
        head = "".join(
            f'<th scope="col">{html_text(sub.label or sub.name)}</th>'
            for sub in columns
        )
        body = ""
        for row in rows:
            if not isinstance(row, Mapping):
                body += (
                    f'<tr><td colspan="{len(columns)}">{_lines(_text(row))}</td></tr>'
                )
                continue
            values = self._values(field.fields, row)
            names = self._shown(field.fields, row, values)
            cells = (
                self._value(sub, values[sub.name], f"{path}.{sub.name}")
                if sub.name in names
                else ""
                for sub in columns
            )
            body += f"<tr>{''.join(f'<td>{cell or _DASH}</td>' for cell in cells)}</tr>"
        table = (
            f"<table{self.css('table table-sm table-bordered')}>"
            f"<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"
        )
        return (
            table if self.is_plain else f'<div class="table-responsive">{table}</div>'
        )


def _initial(field: FormFieldBase) -> Any:
    """Lo que muestra el formulario en un campo de solo lectura."""
    if hasattr(field, "options"):
        chosen = initial_choices(field)
        values = [o.value for o in all_options(field) if o.value in chosen]
        return values if is_multiple(field) else next(iter(values), field.default_value)
    if field.field_type_value == "checkbox":
        return initially_checked(field)
    return field.default_value


def _section(item: Any, body: str, level: int) -> str:
    title = f"<h{level}>{html_text(item.title)}</h{level}>" if item.title else ""
    text = f"<p>{html_text(item.description)}</p>" if item.description else ""
    return f"<section>{title}{text}{body}</section>"


def _as_list(value: Any) -> List[Any]:
    return value if isinstance(value, list) else [value]


def _join(items: List[str]) -> str:
    if len(items) < 2:
        return "".join(items)
    return f"<ul>{''.join(f'<li>{item}</li>' for item in items)}</ul>"


def _lines(value: Any) -> str:
    return "<br>".join(html_text(value).splitlines())


def _text(value: Any) -> str:
    if isinstance(value, bool):
        return t("view.yes" if value else "view.no")
    if isinstance(value, float):
        value = Decimal(str(value))
    if isinstance(value, Decimal) and value.is_finite():
        return format(value, "f")  # sin notación científica
    return str(value)


def _date(kind: str, value: Any) -> Optional[str]:
    """Una fecha u hora en el formato del idioma, o None si no lo es."""
    try:
        if kind == "date":
            return date.fromisoformat(value).strftime(t("view.date"))
        if kind == "time":
            return _clock(time.fromisoformat(value))
        if kind == "datetime-local":
            moment = datetime.fromisoformat(value)
            return f"{moment.strftime(t('view.date'))} {_clock(moment.timetz())}"
    except (TypeError, ValueError):
        pass
    return None


def _clock(moment: time) -> str:
    text = moment.replace(tzinfo=None, microsecond=0).isoformat()
    zone = moment.isoformat()[len(moment.replace(tzinfo=None).isoformat()) :]
    return (text[:-3] if text.endswith(":00") else text) + (f" {zone}" if zone else "")


def _link(value: Any) -> str:
    text = html_text(value)
    if not str(value).lower().startswith(("http://", "https://")):
        return text
    return f'<a href="{html_attr(value)}" rel="noopener noreferrer">{text}</a>'


def _file(value: Any) -> str:
    """El nombre o la dirección del archivo; de su contenido, solo el tamaño."""
    if isinstance(value, Mapping):
        value = value.get("filename") or value.get("name") or ""
    name = file_name(value) if is_file(value) else ""
    if name:
        return html_text(name)
    is_name = isinstance(value, str) and len(value) <= _MAX_FILE_TEXT
    if is_name and value and not value.lower().startswith("data:"):
        return _link(value)
    size = file_size(value)
    detail = f" ({format_size(size)})" if size is not None and value != "" else ""
    return html_text(t("view.file") + detail)

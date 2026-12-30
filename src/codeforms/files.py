"""Control de los archivos enviados con un ``FileField``.

Un archivo puede ser el objeto que da el framework (FastAPI, Flask, Django), ``bytes`` o un
texto en base64, con o sin ``data:``. No se mira el contenido: el nombre y el tipo los elige
quien lo envía.
"""

import mimetypes
import re
from io import SEEK_END
from typing import Any, List, Optional

from codeforms.i18n import t

# Los tipos propios de Python: los del sistema cambian de una máquina a otra
_TYPES = mimetypes.MimeTypes()
_ALIASES = {
    "application/x-zip-compressed": "application/zip",
    "application/xml": "text/xml",
    "audio/mp3": "audio/mpeg",
    "audio/vnd.wave": "audio/wav",
    "audio/x-wav": "audio/wav",
    "image/jpg": "image/jpeg",
}
_DATA_URL = re.compile(r"data:([^;,]*)[^,]*?(;base64)?,", re.I)
_BASE64 = re.compile(r"[A-Za-z0-9+/_-]*={0,2}")


def accept_tokens(accept: Optional[str]) -> List[str]:
    """Las partes de ``accept``; ninguna si permite todo."""
    tokens = [token.strip().lower() for token in (accept or "").split(",")]
    tokens = [token for token in tokens if token]
    if any(token in ("*", "*/*", ".*") for token in tokens):
        return []
    # "pdf", sin punto, es un error común
    return [
        token if token[0] == "." or "/" in token else f".{token}" for token in tokens
    ]


def is_file(value: Any) -> bool:
    return hasattr(value, "filename") or hasattr(value, "read")


def file_name(value: Any) -> str:
    name = getattr(value, "filename", None)
    if name is None and not hasattr(value, "filename"):  # Django usa ``name``
        name = getattr(value, "name", None)
    return name if isinstance(name, str) else ""


def is_blank_file(value: Any) -> bool:
    """Así llega un campo de archivo sin elegir."""
    return hasattr(value, "filename") and not value.filename


def file_size(value: Any) -> Optional[int]:
    """Tamaño en bytes, o None si no se puede saber."""
    if isinstance(value, (bytes, bytearray)):
        return len(value)
    if isinstance(value, str):
        return _base64_size(value)
    size = getattr(value, "size", None)
    if isinstance(size, int):
        return size
    for stream in (getattr(value, "stream", None), getattr(value, "file", None), value):
        try:
            position = stream.tell()
            stream.seek(0, SEEK_END)
            size = stream.tell()
            stream.seek(position)
        except (AttributeError, OSError, TypeError, ValueError):
            continue
        if isinstance(size, int):
            return size
    return None


def _base64_size(text: str) -> Optional[int]:
    prefix = _DATA_URL.match(text)
    if prefix:
        if not prefix.group(2):
            return None
        text = text[prefix.end() :]
    text = "".join(text.split())
    if not _BASE64.fullmatch(text):
        return None
    digits = len(text.rstrip("="))
    return None if digits % 4 == 1 else digits * 3 // 4


def check_files(field: Any, value: Any, with_type: bool) -> List[str]:
    """Mensajes por la cantidad, el tamaño y, con ``with_type``, el tipo."""
    tokens = accept_tokens(field.accept) if with_type else []
    if field.max_size is None and field.max_files is None and not tokens:
        return []
    values = value if isinstance(value, list) else [value]
    errors = []
    if field.max_files is not None and len(values) > field.max_files:
        errors.append(t("file.max_files", max=field.max_files))
    for item in values:
        message = _check_file(field, item, tokens)
        if message and message not in errors:
            errors.append(message)
    return errors


def _check_file(field: Any, value: Any, tokens: List[str]) -> Optional[str]:
    if not isinstance(value, (str, bytes, bytearray)) and not is_file(value):
        return t("file.invalid")
    if field.max_size is not None:
        size = file_size(value)
        if size is None:
            return t("file.invalid")
        if size > field.max_size:
            return t("file.max_size", max=format_size(field.max_size))
    if tokens and not _is_accepted(value, tokens):
        return t("file.accept", accept=field.accept)
    return None


def _is_accepted(value: Any, tokens: List[str]) -> bool:
    name, declared = "", ""
    if isinstance(value, str):
        prefix = _DATA_URL.match(value)
        declared = prefix.group(1) if prefix else ""
    elif is_file(value):
        name = file_name(value).lower()
        declared = getattr(value, "content_type", None) or ""
    if not name and not declared:
        return not is_file(value)  # un texto en base64 no dice de qué tipo es
    if any(token[0] == "." and name.endswith(token) for token in tokens):
        return True

    declared = _normalize(declared)
    extension = re.search(r"\.[^./\\]+$", name)
    known = _TYPES.types_map[True].get(extension.group()) if extension else None
    # Manda la extensión: "a.html" no es una imagen aunque lo declare quien lo envía
    kind = _normalize(known) if known else declared
    if not name and any(token[0] == "." for token in tokens):
        accepted = {_TYPES.types_map[True].get(token) for token in tokens}
        if kind in {_normalize(item) for item in accepted if item}:
            return True
    return any(
        kind.startswith(token[:-1])
        if token.endswith("/*")
        else kind == _normalize(token)
        for token in tokens
    )


def _normalize(kind: str) -> str:
    kind = kind.split(";")[0].strip().lower()
    return _ALIASES.get(kind, kind)


def format_size(size: int) -> str:
    """Redondea hacia abajo: no promete más de lo que se acepta."""
    for unit, factor in (("GB", 1024**3), ("MB", 1024**2), ("KB", 1024)):
        if size >= factor:
            tenths = size * 10 // factor
            return f"{tenths // 10}{f'.{tenths % 10}' if tenths % 10 else ''} {unit}"
    return f"{size} bytes"

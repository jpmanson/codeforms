import re
from datetime import date, datetime
from enum import Enum
from typing import Any, Dict, List, Literal, Optional, Set, Union
from uuid import UUID, uuid4

from pydantic import (
    BaseModel,
    Field,
    field_validator,
    model_validator,
    validate_email,
)

from codeforms.i18n import t


class FieldType(str, Enum):
    TEXT = "text"
    PASSWORD = "password"
    EMAIL = "email"
    NUMBER = "number"
    DATE = "date"
    DATETIME = "datetime-local"
    TIME = "time"
    CHECKBOX = "checkbox"
    RADIO = "radio"
    SELECT = "select"
    TEXTAREA = "textarea"
    FILE = "file"
    HIDDEN = "hidden"
    URL = "url"
    LIST = "list"
    OBJECT_LIST = "object-list"


class ValidationRule(BaseModel):
    type: str  # required, min, max, regex, etc.
    value: Any
    message: str


class VisibilityRule(BaseModel):
    """Regla de visibilidad condicional para un campo.

    Con ``any_of`` la regla se cumple si se cumple alguna de las alternativas, y
    ``field``, ``operator`` y ``value`` no se usan.
    """

    field: str = ""  # nombre del campo del que depende
    # equals, not_equals, in, not_in, gt, gte, lt, lte, contains, not_contains,
    # is_empty, is_not_empty
    operator: str = "equals"
    value: Any = None  # valor a comparar
    any_of: Optional[List["VisibilityRule"]] = None

    @model_validator(mode="after")
    def validate_target(self) -> "VisibilityRule":
        if not self.field and not self.any_of:
            raise ValueError(t("visibility.field_or_any_of"))
        return self


class FieldComparison(BaseModel):
    """Compara el valor de un campo con el de otro, por ejemplo "hasta" con "desde".

    Si falta alguno de los dos valores no hay nada que comparar.
    """

    field: str  # nombre del otro campo
    operator: Literal["gt", "gte", "lt", "lte", "equals", "not_equals"]
    message: Optional[str] = None  # sin él, uno en el idioma activo


class SelectOption(BaseModel):
    value: str
    label: str
    selected: bool = False


class DependentOptionsConfig(BaseModel):
    """Configuración para opciones dependientes de otro campo."""

    depends_on: str  # nombre del campo padre
    options_map: Dict[str, List[SelectOption]]  # valor_padre → opciones disponibles


class FormFieldBase(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    name: str
    label: Union[str, None]
    field_type: Union[FieldType, str]
    required: bool = False
    placeholder: Optional[str] = None
    default_value: Optional[Any] = None
    help_text: Optional[str] = None
    validation_rules: List[ValidationRule] = Field(default_factory=list)
    css_classes: Optional[str] = None
    readonly: bool = False
    attributes: Dict[str, str] = Field(default_factory=dict)
    visible_when: Optional[List[VisibilityRule]] = None
    dependent_options: Optional[DependentOptionsConfig] = None
    compare_with: Optional[List[FieldComparison]] = None

    @field_validator("attributes", mode="before")
    @classmethod
    def coerce_attributes_to_strings(cls, v: Any) -> Dict[str, str]:
        """Coerce all attribute values to strings to handle cases like data_flags=1."""
        if v is None:
            return {}
        if isinstance(v, dict):
            return {str(k): str(val) for k, val in v.items()}
        return v

    model_config = {
        "json_serializers": {
            UUID: str,
            datetime: lambda v: v.isoformat(),
            date: lambda v: v.isoformat(),
        }
    }

    @property
    def field_type_value(self) -> str:
        """Return the field_type as a plain string, whether it is a FieldType enum or str."""
        ft = self.field_type
        return ft.value if isinstance(ft, FieldType) else ft

    def export(self, output_format: str = "html", **kwargs) -> str:
        """Método genérico para exportar el campo en diferentes formatos"""
        from codeforms.export import field_exporter

        return field_exporter(self, output_format, kwargs=kwargs)


class CheckboxField(FormFieldBase):
    field_type: FieldType = FieldType.CHECKBOX
    checked: bool = False
    value: str = "on"  # Valor por defecto cuando está marcado

    @field_validator("default_value")
    @classmethod
    def validate_default_value(cls, v: Any) -> Any:
        if v is not None and not isinstance(v, bool):
            raise ValueError(t("checkbox.default_must_be_boolean"))
        return v


class CheckboxGroupField(FormFieldBase):
    field_type: FieldType = FieldType.CHECKBOX
    options: List[SelectOption]
    inline: bool = False

    @field_validator("default_value")
    @classmethod
    def validate_default_value(cls, v: Any) -> Any:
        if v is not None and not isinstance(v, list):
            raise ValueError(t("checkbox_group.default_must_be_list"))
        return v


class RadioField(FormFieldBase):
    field_type: FieldType = FieldType.RADIO
    options: List[SelectOption]
    inline: bool = False

    @field_validator("default_value")
    @classmethod
    def validate_default_value(cls, v: Any) -> Any:
        if v is not None and not isinstance(v, str):
            raise ValueError(t("radio.default_must_be_string"))
        return v


class SelectField(FormFieldBase):
    field_type: FieldType = FieldType.SELECT
    options: List[SelectOption]
    multiple: bool = False
    min_selected: Optional[int] = None  # Mínimo de opciones a seleccionar
    max_selected: Optional[int] = None  # Máximo de opciones a seleccionar

    @field_validator("min_selected")
    @classmethod
    def validate_min_selected(cls, v: Optional[int], info: Any) -> Optional[int]:
        if v is not None:
            if v < 0:
                raise ValueError(t("select.min_selected_negative"))
            if not info.data.get("multiple", False):
                raise ValueError(t("select.min_selected_requires_multiple"))
        return v

    @field_validator("max_selected")
    @classmethod
    def validate_max_selected(cls, v: Optional[int], info: Any) -> Optional[int]:
        if v is not None:
            if v < 1:
                raise ValueError(t("select.max_selected_min_value"))
            if not info.data.get("multiple", False):
                raise ValueError(t("select.max_selected_requires_multiple"))
            min_selected = info.data.get("min_selected")
            if min_selected is not None and v < min_selected:
                raise ValueError(t("select.max_less_than_min"))
        return v

    def get_valid_values(self) -> Set[str]:
        """Retorna un conjunto de valores válidos para este campo"""
        return {option.value for option in self.options}


class TextField(FormFieldBase):
    field_type: FieldType = FieldType.TEXT
    minlength: Optional[int] = None
    maxlength: Optional[int] = None
    pattern: Optional[str] = None

    @field_validator("pattern")
    @classmethod
    def validate_pattern(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            try:
                re.compile(v)
            except re.error:
                raise ValueError(t("text.invalid_regex"))
        return v

    def validate_value(self, value: str) -> tuple[bool, Optional[str]]:
        if value is None:
            if self.required:
                return False, t("field.required")
            return True, None

        if self.minlength and len(value) < self.minlength:
            return False, t("text.minlength", min=self.minlength)

        if self.maxlength and len(value) > self.maxlength:
            return False, t("text.maxlength", max=self.maxlength)

        if self.pattern and not re.match(self.pattern, value):
            return False, t("text.pattern_mismatch")

        return True, None


class EmailField(FormFieldBase):
    field_type: FieldType = FieldType.EMAIL

    @field_validator("default_value")
    @classmethod
    def validate_default_value(cls, v: Any) -> Any:
        if v is not None:
            validate_email(v)
        return v


class NumberField(FormFieldBase):
    field_type: FieldType = FieldType.NUMBER
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    step: Optional[float] = None


class DateField(FormFieldBase):
    field_type: FieldType = FieldType.DATE
    min_date: Optional[date] = None
    max_date: Optional[date] = None


class DateTimeField(FormFieldBase):
    """Fecha y hora, sin zona horaria (YYYY-MM-DDTHH:MM)."""

    field_type: FieldType = FieldType.DATETIME


class TimeField(FormFieldBase):
    """Hora del día (HH:MM)."""

    field_type: FieldType = FieldType.TIME


class ContentField(FormFieldBase):
    """Texto fijo entre los campos: se muestra, pero no pide ni guarda datos.

    ``content`` admite un Markdown mínimo: títulos (#), listas (-), **negrita**,
    enlaces [texto](https://...) y separadores (---).
    """

    field_type: str = "content"
    label: Optional[str] = None
    content: str = ""


class FileField(FormFieldBase):
    field_type: FieldType = FieldType.FILE
    accept: Optional[str] = None
    multiple: bool = False
    max_size: Optional[int] = None  # Tamaño máximo de cada archivo, en bytes
    max_files: Optional[int] = None  # Máximo de archivos

    @field_validator("max_size")
    @classmethod
    def validate_max_size(cls, v: Optional[int]) -> Optional[int]:
        if v is not None and v < 1:
            raise ValueError(t("file.max_size_min_value"))
        return v

    @field_validator("max_files")
    @classmethod
    def validate_max_files(cls, v: Optional[int], info: Any) -> Optional[int]:
        if v is not None:
            if v < 1:
                raise ValueError(t("file.max_files_min_value"))
            if not info.data.get("multiple", False):
                raise ValueError(t("file.max_files_requires_multiple"))
        return v


class HiddenField(FormFieldBase):
    field_type: FieldType = FieldType.HIDDEN
    value: Union[str, int, float, bool] = ""


class UrlField(FormFieldBase):
    """Campo para URLs"""

    field_type: FieldType = FieldType.URL
    minlength: Optional[int] = None
    maxlength: Optional[int] = None

    @field_validator("default_value")
    @classmethod
    def validate_url(cls, v: Any) -> Any:
        if v is not None and isinstance(v, str):
            # Validación básica de URL
            if not v.startswith(("http://", "https://")):
                raise ValueError(t("url.invalid_scheme"))
        return v


class TextareaField(FormFieldBase):
    """Campo de texto multilínea"""

    field_type: FieldType = FieldType.TEXTAREA
    minlength: Optional[int] = None
    maxlength: Optional[int] = None
    rows: Optional[int] = 3
    cols: Optional[int] = None


class ListField(FormFieldBase):
    """Campo para listas de valores primitivos (ej: lista de participantes)."""

    field_type: FieldType = FieldType.LIST
    min_items: Optional[int] = None
    max_items: Optional[int] = None
    item_type: str = "text"  # Tipo de cada item en la lista


class ObjectListField(FormFieldBase):
    """Campo para listas de objetos homogéneos validados por subcampos."""

    field_type: FieldType = FieldType.OBJECT_LIST
    min_items: Optional[int] = None
    max_items: Optional[int] = None
    fields: List[Any] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def resolve_object_fields(cls, data: Any) -> Any:
        if isinstance(data, dict) and "fields" in data:
            from codeforms.registry import resolve_content_item

            data = data.copy()
            data["fields"] = [resolve_content_item(item) for item in data["fields"]]
        return data

    @model_validator(mode="after")
    def validate_object_fields(self) -> "ObjectListField":
        names = [field.name for field in self.fields]
        if len(names) != len(set(names)):
            raise ValueError(
                t("form.unique_field_names_in_group", title=self.label or self.name)
            )
        check_comparisons(self.fields)
        return self


class FieldGroup(BaseModel):
    """Representa un grupo de campos en un formulario para organización en secciones"""

    container_type: str = "group"  # Discriminador explícito para distinguir de FormStep
    id: UUID = Field(default_factory=uuid4)
    title: str
    description: Optional[str] = None
    fields: List[Any]
    css_classes: Optional[str] = None
    attributes: Dict[str, str] = Field(default_factory=dict)
    collapsible: bool = False  # Si el grupo puede colapsarse
    collapsed: bool = False  # Si el grupo está colapsado por defecto

    model_config = {
        "json_serializers": {
            UUID: str,
            datetime: lambda v: v.isoformat(),
            date: lambda v: v.isoformat(),
        }
    }

    @model_validator(mode="before")
    @classmethod
    def resolve_group_fields(cls, data: Any) -> Any:
        """Resolve field dicts to instances using the registry."""
        if isinstance(data, dict) and "fields" in data:
            from codeforms.registry import resolve_content_item

            data = data.copy()
            data["fields"] = [resolve_content_item(item) for item in data["fields"]]
        return data

    @model_validator(mode="after")
    def validate_field_names_in_group(self) -> "FieldGroup":
        """Valida que los nombres de campos dentro del grupo sean únicos"""
        names = [field.name for field in self.fields]
        if len(names) != len(set(names)):
            raise ValueError(t("form.unique_field_names_in_group", title=self.title))
        return self

    def export(self, output_format: str = "html", **kwargs) -> str:
        """Método para exportar el grupo de campos en diferentes formatos"""
        from codeforms.export import group_exporter

        return group_exporter(self, output_format, kwargs=kwargs)


class FormStep(BaseModel):
    """Representa un paso en un formulario multi-paso (wizard).

    Agrupa campos y/o grupos de campos en una secuencia lógica.
    Se diferencia de FieldGroup mediante el discriminador explícito type="step".
    """

    type: Literal["step"] = "step"  # Discriminador explícito (RISK-1)
    id: UUID = Field(default_factory=uuid4)
    title: str
    description: Optional[str] = None
    content: List[Any]  # Puede contener campos y/o FieldGroups
    css_classes: Optional[str] = None
    attributes: Dict[str, str] = Field(default_factory=dict)
    validation_mode: str = "on_next"  # on_next | on_submit | on_change
    skippable: bool = False

    model_config = {
        "json_serializers": {
            UUID: str,
            datetime: lambda v: v.isoformat(),
            date: lambda v: v.isoformat(),
        }
    }

    @field_validator("attributes", mode="before")
    @classmethod
    def coerce_attributes_to_strings(cls, v: Any) -> Dict[str, str]:
        if v is None:
            return {}
        if isinstance(v, dict):
            return {str(k): str(val) for k, val in v.items()}
        return v

    @model_validator(mode="before")
    @classmethod
    def resolve_step_content(cls, data: Any) -> Any:
        """Resolver items del contenido del paso usando el registry."""
        if isinstance(data, dict) and "content" in data:
            from codeforms.registry import resolve_content_item

            data = data.copy()
            data["content"] = [resolve_content_item(item) for item in data["content"]]
        return data

    @property
    def fields(self) -> List[FormFieldBase]:
        """Devuelve una lista plana de todos los campos en este paso,
        incluyendo campos dentro de FieldGroups anidados (RISK-2)."""
        all_fields = []
        for item in self.content:
            if isinstance(item, FieldGroup):
                all_fields.extend(item.fields)
            elif isinstance(item, FormFieldBase):
                all_fields.append(item)
        return all_fields

    def export(self, output_format: str = "html", **kwargs) -> str:
        """Exportar el paso en diferentes formatos."""
        from codeforms.export import step_exporter

        return step_exporter(self, output_format, kwargs=kwargs)


def all_options(field: Any) -> List[SelectOption]:
    """Las opciones del campo más las que aparecen según otro (``dependent_options``)."""
    options = {option.value: option for option in field.options}
    if field.dependent_options:
        for dependent in field.dependent_options.options_map.values():
            for option in dependent:
                options.setdefault(option.value, option)
    return list(options.values())


_ORDERED_TYPES = ("number", "date", "datetime-local", "time")
_TEXT_TYPES = ("text", "email", "password")  # solo se sabe si son iguales


def comparison_problem(
    field: FormFieldBase, rule: FieldComparison, fields: List[Any]
) -> Optional[str]:
    """La clave del mensaje si los dos campos no se pueden comparar."""
    other = next((item for item in fields if item.name == rule.field), None)
    if other is None or other is field:
        return "compare.unknown_field"
    kind = field.field_type_value
    is_equality = rule.operator in ("equals", "not_equals")
    if kind != other.field_type_value or not (
        kind in _ORDERED_TYPES or (is_equality and kind in _TEXT_TYPES)
    ):
        return "compare.not_comparable"
    return None


def check_comparisons(fields: List[Any]) -> None:
    for field in fields:
        for rule in field.compare_with or []:
            problem = comparison_problem(field, rule, fields)
            if problem:
                raise ValueError(t(problem, name=field.name, other=rule.field))


def initial_choices(field: Any) -> Set[str]:
    """Valores elegidos al mostrar un campo con opciones: ``default_value`` si tiene, y si no
    las opciones marcadas con ``selected``."""
    value = field.default_value
    if value is None:
        return {option.value for option in field.options if option.selected}
    return {str(item) for item in (value if isinstance(value, list) else [value])}


def initially_checked(field: Any) -> bool:
    """Si una casilla se muestra marcada. ``default_value`` tiene prioridad."""
    value = field.default_value
    if value is None:
        return bool(getattr(field, "checked", False))
    return str(value).lower() in ("true", "on", "1") or value == getattr(
        field, "value", None
    )


def input_text(value: Any) -> str:
    """Un valor inicial como texto; las fechas, en el formato de los campos HTML."""
    return value.isoformat() if hasattr(value, "isoformat") else str(value)

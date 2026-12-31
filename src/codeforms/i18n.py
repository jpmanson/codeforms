"""
Internationalization (i18n) module for codeforms.

Provides a configurable message system with locale-based message loading.
Default locale is English ('en'). Spanish ('es') is also included.

Usage:
    from codeforms.i18n import set_locale, get_locale, t, register_locale

    # Change locale globally
    set_locale('es')

    # Get a translated message
    msg = t('field.required')  # "Este campo es requerido"

    # With interpolation
    msg = t('field.required_named', name='email')  # "El campo email es requerido"

    # Register a custom locale
    register_locale('fr', {
        'field.required': 'Ce champ est obligatoire',
        ...
    })
"""

from __future__ import annotations

import copy
from typing import Any, Dict, Optional

# --- Message catalogs per locale ---

_MESSAGES_EN: Dict[str, str] = {
    # Field-level validation
    "field.required": "This field is required",
    "field.required_named": "The field {name} is required",
    # TextField
    "text.minlength": "Minimum length is {min}",
    "text.maxlength": "Maximum length is {max}",
    "text.pattern_mismatch": "Value does not match the required pattern",
    "text.invalid_regex": "Invalid regex pattern",
    # Vista de solo lectura
    "view.yes": "Yes",
    "view.no": "No",
    "view.date": "%Y-%m-%d",
    "view.file": "Attached file",
    # FileField
    "file.invalid": "Invalid file",
    "file.max_size": "The file must not be larger than {max}",
    "file.max_files": "Maximum number of files is {max}",
    "file.accept": "File type not allowed. Allowed: {accept}",
    "file.max_size_min_value": "max_size must be at least 1",
    "file.max_files_min_value": "max_files must be at least 1",
    "file.max_files_requires_multiple": "max_files can only be used with multiple=True",
    # EmailField
    "email.invalid": "Invalid email",
    # NumberField
    "number.min_value": "Value must be greater than or equal to {min}",
    "number.max_value": "Value must be less than or equal to {max}",
    "number.invalid": "Must be a valid number",
    # DateField
    "date.min_date": "Date must be after {min}",
    "date.max_date": "Date must be before {max}",
    "date.invalid_format": "Must be a valid date in YYYY-MM-DD format",
    # SelectField
    "select.invalid_option": "Invalid option selected",
    "select.invalid_options": "Invalid options selected",
    "select.invalid_option_value": "Invalid option: {value}. Must be one of: {valid}",
    "select.invalid_values": "Invalid values: {values}",
    "select.min_selected": "Must select at least {min} options",
    "select.max_selected": "Can select at most {max} options",
    "select.value_must_be_list": "Value must be a list",
    "select.min_selected_negative": "min_selected cannot be negative",
    "select.min_selected_requires_multiple": "min_selected can only be used with multiple=True",
    "select.max_selected_min_value": "max_selected must be greater than 0",
    "select.max_selected_requires_multiple": "max_selected can only be used with multiple=True",
    "select.max_less_than_min": "max_selected must be greater than or equal to min_selected",
    "select.invalid_value_must_be_one_of": "Invalid value. Must be one of: {valid}",
    # RadioField
    "radio.invalid_option": "Invalid option selected",
    "radio.default_must_be_string": "Default value must be a string",
    # CheckboxField
    "checkbox.must_be_boolean": "Must be a boolean value",
    "checkbox.default_must_be_boolean": "Default value must be a boolean",
    # CheckboxGroupField
    "checkbox_group.default_must_be_list": "Default value must be a list of values",
    "checkbox_group.invalid_options": "Invalid options selected",
    # UrlField
    "url.invalid_scheme": "URL must start with http:// or https://",
    # Form-level
    "form.unique_field_names": "Field names must be unique in the form",
    "form.unique_field_names_in_group": "Field names must be unique within group '{title}'",
    "form.validation_success": "Data validated successfully",
    "form.validation_error": "Validation error",
    "form.data_validation_error": "Data validation error",
    # Export / HTML
    "export.fix_errors": "Please fix the following errors:",
    "export.submit": "Submit",
    "export.field_required": "The field {label} is required",
    # Wizard / Multi-step
    "wizard.not_a_wizard_form": "This form is not configured as a wizard (no steps found)",
    "wizard.invalid_step_index": "Invalid step index {index}, must be between 0 and {max}",
    "wizard.step_validation_failed": "Validation failed for step {step}",
    "wizard.validation_failed": "Wizard validation failed",
    # Visibility
    "visibility.unknown_operator": "Unknown visibility operator: {operator}",
    "visibility.field_or_any_of": "A visibility rule needs 'field' or 'any_of'",
    # Comparación con otro campo
    "compare.unknown_field": "'{name}' is compared with '{other}', which is not another field of the form",
    "compare.not_comparable": "'{name}' and '{other}' cannot be compared: they must be of the same type, and texts can only be equal or different",
    "compare.gt": "Must be greater than “{other}”",
    "compare.gte": "Must be greater than or equal to “{other}”",
    "compare.lt": "Must be less than “{other}”",
    "compare.lte": "Must be less than or equal to “{other}”",
    "compare.date.gt": "Must be after “{other}”",
    "compare.date.gte": "Cannot be before “{other}”",
    "compare.date.lt": "Must be before “{other}”",
    "compare.date.lte": "Cannot be after “{other}”",
    "compare.equals": "Must be the same as “{other}”",
    "compare.not_equals": "Must be different from “{other}”",
    "field.invalid_value": "Invalid value",
    "list.min_items": "Add at least {min} items",
    "list.max_items": "Add at most {max} items",
    "list.expected_min": "Expected at least {min} items",
    "list.expected_max": "Expected at most {max} items",
    "list.item_must_be_object": "Each item must be an object",
    "list.unknown_fields": "Unknown fields: {names}",
    "number.step": "Must be in steps of {step} starting at {min}",
    "number.gt": "Value must be greater than {limit}",
    "number.lt": "Value must be less than {limit}",
    "schema.not_an_object": "It is not a JSON Schema of type 'object' with 'properties'",
    "schema.unsupported": "'{keyword}' is not supported here",
    "schema.unknown_type": "Its type is missing or not supported",
    "schema.nested_object": "Objects inside other objects are not supported: only lists of objects",
    "schema.nested_list": "Lists inside other lists are not supported",
    "schema.recursive": "It refers to itself",
    "schema.reference": "The reference '{reference}' cannot be resolved",
    "schema.too_complex": "The schema is too complex",
    "schema.invalid_value": "Invalid configuration: {error}",
    "schema.missing_property": "It is required but it is not in 'properties'",
    "schema.optional_in_then": "'{name}' only exists under a condition, and it must also be required there",
    "schema.ignored": "'{keyword}' is not checked",
    "schema.format": "The format '{format}' is not checked",
    "schema.options_as_text": "The options are not texts: the form returns them as text",
    "schema.integer_items": "Items are checked as numbers, not as integers",
    "schema.condition_ignored": "A condition cannot be expressed in a form and is not checked",
    "schema.shown_when_required": "It is only required under a condition: the form only shows it in that case",
    "datetime.invalid": "Must be a valid date and time",
    "time.invalid": "Must be a valid time in HH:MM format",
    "export.select_placeholder": "— Select —",
    "export.add_row": "Add",
    "export.remove_row": "Remove",
    "export.row": "Row {number}",
    "export.error_summary": "Fields to fix: {count}",
    "formjs.not_a_form": "It is not a form-js form: 'components' is missing",
    "formjs.unsupported_component": "Component type '{type}' is not supported",
    "formjs.unsupported_property": "'{property}' is not supported",
    "formjs.expression": "'{property}' does not support expressions: use a fixed value",
    "formjs.ignored_property": "'{property}' is ignored",
    "formjs.key_missing": "The key is missing",
    "formjs.key_invalid": "The key '{key}' may only have letters, numbers and underscores, and must start with a letter",
    "formjs.key_repeated": "The key '{key}' is used by more than one field",
    "formjs.no_options": "It needs at least one fixed option",
    "formjs.option_repeated": "The option value '{value}' is repeated",
    "formjs.invalid_value": "Invalid configuration: {error}",
    "formjs.comparison_invalid": "'{value}' is not a comparison: write an operator and a key, such as '>= start'",
    "formjs.condition_invalid": "The condition to hide it is not supported: {error}",
    "formjs.condition_unknown": "The condition to hide it uses '{key}', which is not a field of this form",
    "formjs.condition_readonly": "The condition to hide it uses '{key}', which is read-only and is not submitted",
    "formjs.condition_in_list": "In a list, a condition can only use fields of the same row, as 'this.{key}'",
    "formjs.condition_null": "The condition depends on the version of form-js because of '{key}': it may be empty, of another type, or a date compared as text",
    "formjs.condition_not_exported": "The condition to show it cannot be written for form-js",
    "formjs.not_checked": "form-js does not have '{property}': it is not exported",
    "formjs.hidden_field": "form-js does not have hidden fields: it is not exported",
    "formjs.step_as_group": "form-js does not have steps: '{title}' is exported as a group",
    "formjs.read_as_expression": "form-js would read '{text}' as an expression",
    "formjs.list_default": "form-js does not have initial rows with data: only their number is exported",
    "rjsf.condition": "The condition to show it cannot be written as JSON Schema: it is always shown",
    "rjsf.content": "Fixed texts are not exported",
    "rjsf.dependent_options": "All the options are shown: they cannot depend on '{field}'",
    "rjsf.group": "The fields of '{title}' are exported without the group: it would change the data",
    "rjsf.not_checked": "'{property}' is not checked in the browser",
    "feel.unexpected": "unexpected '{token}'",
    "feel.end": "it is incomplete",
    "feel.too_complex": "it is too complex",
    "feel.ordering": "only numbers and texts can be compared with < or >",
}

_MESSAGES_ES: Dict[str, str] = {
    # Validación a nivel de campo
    "field.required": "Este campo es requerido",
    "field.required_named": "El campo {name} es requerido",
    # TextField
    "text.minlength": "La longitud mínima es {min}",
    "text.maxlength": "La longitud máxima es {max}",
    "text.pattern_mismatch": "El valor no coincide con el patrón requerido",
    "text.invalid_regex": "Patrón regex inválido",
    # Vista de solo lectura
    "view.yes": "Sí",
    "view.no": "No",
    "view.date": "%d/%m/%Y",
    "view.file": "Archivo adjunto",
    # FileField
    "file.invalid": "Archivo inválido",
    "file.max_size": "El archivo no puede superar los {max}",
    "file.max_files": "La cantidad máxima de archivos es {max}",
    "file.accept": "Tipo de archivo no permitido. Permitidos: {accept}",
    "file.max_size_min_value": "max_size debe ser al menos 1",
    "file.max_files_min_value": "max_files debe ser al menos 1",
    "file.max_files_requires_multiple": "max_files solo puede usarse con multiple=True",
    # EmailField
    "email.invalid": "Email inválido",
    # NumberField
    "number.min_value": "El valor debe ser mayor o igual a {min}",
    "number.max_value": "El valor debe ser menor o igual a {max}",
    "number.invalid": "Debe ser un número válido",
    # DateField
    "date.min_date": "La fecha debe ser posterior a {min}",
    "date.max_date": "La fecha debe ser anterior a {max}",
    "date.invalid_format": "Debe ser una fecha válida en formato YYYY-MM-DD",
    # SelectField
    "select.invalid_option": "Opción inválida seleccionada",
    "select.invalid_options": "Opciones inválidas seleccionadas",
    "select.invalid_option_value": "Opción inválida: {value}. Debe ser una de: {valid}",
    "select.invalid_values": "Valores inválidos: {values}",
    "select.min_selected": "Debe seleccionar al menos {min} opciones",
    "select.max_selected": "Puede seleccionar máximo {max} opciones",
    "select.value_must_be_list": "El valor debe ser una lista",
    "select.min_selected_negative": "min_selected no puede ser negativo",
    "select.min_selected_requires_multiple": "min_selected solo puede usarse con multiple=True",
    "select.max_selected_min_value": "max_selected debe ser mayor que 0",
    "select.max_selected_requires_multiple": "max_selected solo puede usarse con multiple=True",
    "select.max_less_than_min": "max_selected debe ser mayor o igual que min_selected",
    "select.invalid_value_must_be_one_of": "Valor inválido. Debe ser uno de: {valid}",
    # RadioField
    "radio.invalid_option": "Opción inválida seleccionada",
    "radio.default_must_be_string": "El valor por defecto debe ser una cadena",
    # CheckboxField
    "checkbox.must_be_boolean": "Debe ser un valor booleano",
    "checkbox.default_must_be_boolean": "El valor por defecto debe ser un booleano",
    # CheckboxGroupField
    "checkbox_group.default_must_be_list": "El valor por defecto debe ser una lista de valores",
    "checkbox_group.invalid_options": "Opciones inválidas seleccionadas",
    # UrlField
    "url.invalid_scheme": "La URL debe comenzar con http:// o https://",
    # Formulario
    "form.unique_field_names": "Los nombres de los campos deben ser únicos en el formulario",
    "form.unique_field_names_in_group": "Los nombres de los campos deben ser únicos dentro del grupo '{title}'",
    "form.validation_success": "Datos validados correctamente",
    "form.validation_error": "Error en la validación",
    "form.data_validation_error": "Error en la validación de datos",
    # Exportación / HTML
    "export.fix_errors": "Por favor corrija los siguientes errores:",
    "export.submit": "Enviar",
    "export.field_required": "El campo {label} es requerido",
    # Wizard / Multi-paso
    "wizard.not_a_wizard_form": "Este formulario no está configurado como wizard (no se encontraron pasos)",
    "wizard.invalid_step_index": "Índice de paso inválido {index}, debe estar entre 0 y {max}",
    "wizard.step_validation_failed": "La validación falló para el paso {step}",
    "wizard.validation_failed": "La validación del wizard falló",
    # Visibilidad
    "visibility.unknown_operator": "Operador de visibilidad desconocido: {operator}",
    "visibility.field_or_any_of": "Una regla de visibilidad necesita 'field' o 'any_of'",
    # Comparación con otro campo
    "compare.unknown_field": "'{name}' se compara con '{other}', que no es otro campo del formulario",
    "compare.not_comparable": "'{name}' y '{other}' no se pueden comparar: tienen que ser del mismo tipo, y los textos solo pueden ser iguales o distintos",
    "compare.gt": "Debe ser mayor que «{other}»",
    "compare.gte": "Debe ser mayor o igual que «{other}»",
    "compare.lt": "Debe ser menor que «{other}»",
    "compare.lte": "Debe ser menor o igual que «{other}»",
    "compare.date.gt": "Debe ser posterior a «{other}»",
    "compare.date.gte": "No puede ser anterior a «{other}»",
    "compare.date.lt": "Debe ser anterior a «{other}»",
    "compare.date.lte": "No puede ser posterior a «{other}»",
    "compare.equals": "Debe ser igual a «{other}»",
    "compare.not_equals": "Debe ser distinto de «{other}»",
    "field.invalid_value": "Valor inválido",
    "list.min_items": "Agregar al menos {min} elementos",
    "list.max_items": "Agregar como máximo {max} elementos",
    "list.expected_min": "Se esperaban al menos {min} elementos",
    "list.expected_max": "Se esperaban como máximo {max} elementos",
    "list.item_must_be_object": "Cada elemento debe ser un objeto",
    "list.unknown_fields": "Campos desconocidos: {names}",
    "number.step": "Debe ir en pasos de {step} a partir de {min}",
    "number.gt": "El valor debe ser mayor a {limit}",
    "number.lt": "El valor debe ser menor a {limit}",
    "schema.not_an_object": "No es un JSON Schema de tipo 'object' con 'properties'",
    "schema.unsupported": "'{keyword}' no está soportado acá",
    "schema.unknown_type": "Falta el tipo o no está soportado",
    "schema.nested_object": "No se admiten objetos dentro de otros: solo listas de objetos",
    "schema.nested_list": "No se admiten listas dentro de otras listas",
    "schema.recursive": "Se refiere a sí mismo",
    "schema.reference": "No se puede resolver la referencia '{reference}'",
    "schema.too_complex": "El esquema es demasiado complejo",
    "schema.invalid_value": "Configuración inválida: {error}",
    "schema.missing_property": "Es obligatorio pero no está en 'properties'",
    "schema.optional_in_then": "'{name}' solo existe con una condición, y además tiene que ser obligatorio en ese caso",
    "schema.ignored": "'{keyword}' no se controla",
    "schema.format": "El formato '{format}' no se controla",
    "schema.options_as_text": "Las opciones no son textos: el formulario las devuelve como texto",
    "schema.integer_items": "Los elementos se controlan como números, no como enteros",
    "schema.condition_ignored": "Hay una condición que no se puede expresar en un formulario y no se controla",
    "schema.shown_when_required": "Solo es obligatorio con una condición: el formulario lo muestra solo en ese caso",
    "datetime.invalid": "Debe ser una fecha y hora válida",
    "time.invalid": "Debe ser una hora válida, en formato HH:MM",
    "export.select_placeholder": "— Seleccionar —",
    "export.add_row": "Agregar",
    "export.remove_row": "Quitar",
    "export.row": "Fila {number}",
    "export.error_summary": "Campos para corregir: {count}",
    "formjs.not_a_form": "No es un formulario de form-js: falta 'components'",
    "formjs.unsupported_component": "El componente de tipo '{type}' no está soportado",
    "formjs.unsupported_property": "'{property}' no está soportado",
    "formjs.expression": "'{property}' no admite expresiones: usar un valor fijo",
    "formjs.ignored_property": "'{property}' se ignora",
    "formjs.key_missing": "Falta la clave (key)",
    "formjs.key_invalid": "La clave '{key}' solo admite letras, números y guion bajo, y debe empezar con una letra",
    "formjs.key_repeated": "La clave '{key}' está en más de un campo",
    "formjs.no_options": "Necesita al menos una opción fija",
    "formjs.option_repeated": "El valor de opción '{value}' está repetido",
    "formjs.invalid_value": "Configuración inválida: {error}",
    "formjs.comparison_invalid": "'{value}' no es una comparación: escribir un operador y una clave, como '>= desde'",
    "formjs.condition_invalid": "La condición para ocultarlo no está soportada: {error}",
    "formjs.condition_unknown": "La condición para ocultarlo usa '{key}', que no es un campo de este formulario",
    "formjs.condition_readonly": "La condición para ocultarlo usa '{key}', que es de solo lectura y no se envía",
    "formjs.condition_in_list": "En una lista, una condición solo puede usar campos de la misma fila, como 'this.{key}'",
    "formjs.condition_null": "La condición depende de la versión de form-js por '{key}': puede estar vacío, ser de otro tipo o ser una fecha comparada como texto",
    "formjs.condition_not_exported": "La condición para mostrarlo no se puede escribir para form-js",
    "formjs.not_checked": "form-js no tiene '{property}': no se exporta",
    "formjs.hidden_field": "form-js no tiene campos ocultos: no se exporta",
    "formjs.step_as_group": "form-js no tiene pasos: '{title}' se exporta como grupo",
    "formjs.read_as_expression": "form-js leería '{text}' como una expresión",
    "formjs.list_default": "form-js no tiene filas iniciales con datos: solo se exporta la cantidad",
    "rjsf.condition": "La condición para mostrarlo no se puede escribir en JSON Schema: se muestra siempre",
    "rjsf.content": "Los textos fijos no se exportan",
    "rjsf.dependent_options": "Se muestran todas las opciones: no pueden depender de '{field}'",
    "rjsf.group": "Los campos de '{title}' se exportan sin el grupo: cambiaría los datos",
    "rjsf.not_checked": "'{property}' no se controla en el navegador",
    "feel.unexpected": "no se esperaba '{token}'",
    "feel.end": "está incompleta",
    "feel.too_complex": "es demasiado compleja",
    "feel.ordering": "con < o > solo se comparan números y textos",
}


# --- Registry ---

_locales: Dict[str, Dict[str, str]] = {
    "en": _MESSAGES_EN,
    "es": _MESSAGES_ES,
}

_current_locale: str = "en"


# --- Public API ---


def get_locale() -> str:
    """Return the current locale code (e.g. 'en', 'es')."""
    return _current_locale


def set_locale(locale: str) -> None:
    """
    Set the current locale.

    Args:
        locale: A locale code that has been registered (e.g. 'en', 'es').

    Raises:
        ValueError: If the locale has not been registered.
    """
    global _current_locale
    if locale not in _locales:
        available = ", ".join(sorted(_locales.keys()))
        raise ValueError(f"Unknown locale '{locale}'. Available locales: {available}")
    _current_locale = locale


def get_available_locales() -> list[str]:
    """Return a sorted list of registered locale codes."""
    return sorted(_locales.keys())


def register_locale(locale: str, messages: Dict[str, str]) -> None:
    """
    Register a new locale or update an existing one.

    If the locale already exists, its messages are *merged* (new keys are
    added, existing keys are overwritten).

    Args:
        locale: Locale code (e.g. 'fr', 'pt').
        messages: Dict mapping message keys to translated strings.
    """
    if locale in _locales:
        _locales[locale].update(messages)
    else:
        _locales[locale] = dict(messages)


def get_messages(locale: Optional[str] = None) -> Dict[str, str]:
    """
    Return a *copy* of the message catalog for the given locale.

    Args:
        locale: Locale code.  Defaults to the current locale.
    """
    loc = locale or _current_locale
    return copy.copy(_locales.get(loc, _locales["en"]))


def t(key: str, **kwargs: Any) -> str:
    """
    Translate a message key using the current locale.

    Supports Python ``str.format()`` interpolation via keyword arguments.

    Args:
        key: Message key (e.g. ``'field.required_named'``).
        **kwargs: Interpolation values (e.g. ``name='email'``).

    Returns:
        The translated (and optionally interpolated) string.
        If the key is not found in the current locale, falls back to the
        English catalog.  If still not found, returns the key itself.
    """
    messages = _locales.get(_current_locale, _locales["en"])
    template = messages.get(key)
    if template is None:
        # Fallback to English
        template = _MESSAGES_EN.get(key, key)
    if kwargs:
        try:
            return template.format(**kwargs)
        except (KeyError, IndexError):
            return template
    return template

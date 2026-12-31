<div align="center">

# codeforms

**Forms as data. Define once in Python or JSON — validate on the backend, render on the frontend.**

[![PyPI version](https://img.shields.io/pypi/v/codeforms.svg)](https://pypi.org/project/codeforms/)
[![Python versions](https://img.shields.io/pypi/pyversions/codeforms.svg)](https://pypi.org/project/codeforms/)
[![Tests](https://github.com/jpmanson/codeforms/actions/workflows/tests.yml/badge.svg)](https://github.com/jpmanson/codeforms/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Built on Pydantic v2](https://img.shields.io/badge/built%20on-Pydantic%20v2-e92063.svg)](https://docs.pydantic.dev/)

</div>

---

## Why codeforms?

Traditional form libraries (Django Forms, WTForms) define forms as **Python classes**. A new form — or a change to an existing one — means a code change, a review and a deploy.

codeforms defines forms as **data**: a Pydantic model that round-trips losslessly to JSON. The same definition can be stored in a database, edited by a non-developer in a form builder, versioned per tenant, and shipped at runtime — while still giving you strict server-side validation and real Pydantic models.

```text
                        ┌──────────────────────┐
  Python  ──────────▶   │                      │  ──────▶  HTML (plain / BS4 / BS5)
                        │        Form          │  ──────▶  JSON Schema (draft-07)
  JSON / DB  ───────▶   │   (single source     │  ──────▶  Client-side JS validation
                        │     of truth)        │  ──────▶  Pydantic model (server-side)
  Form builder  ────▶   │                      │  ──────▶  JSON / dict
                        └──────────────────────┘
```

### What you get

| | |
|---|---|
| 🗃️ **Forms as data** | Full JSON round-trip. Store definitions in a DB, version them, ship them at runtime — no redeploy to change a form. |
| 🛡️ **One source of truth** | The same definition drives server validation, HTML rendering, JSON Schema and client-side JS checks. They cannot drift apart. |
| ⚡ **Pydantic v2 native** | `FormDataValidator.create_model()` builds a real Pydantic model — drops straight into FastAPI, Flask, Litestar or any typed backend. |
| 🔀 **Dynamic logic built in** | Conditional visibility (`visible_when`), dependent options and multi-step wizards — declarative, serializable, and opt-in. |
| 🌍 **i18n out of the box** | English and Spanish included; register any locale at runtime. Validation messages follow the active locale. |
| 🧩 **Extensible by design** | Register your own field types with `register_field_type()` — no core changes, full serialization support. |
| 🔗 **Interoperable** | JSON Schema draft-07 export works with [Angular Formly](https://formly.dev/) and any JSON Schema validator. [React JSON Schema Form](#react-json-schema-form) has its own export. |
| 🪶 **Tiny footprint** | One dependency (`pydantic[email]`). Python 3.9+. MIT. Typed. 800 tests in CI. |

### Where it fits

- **Low-code / form builders** — persist user-designed forms as JSON and validate submissions safely.
- **BPM & workflow engines** — dynamic task forms (approvals, intake, review steps) defined per process, in the spirit of [Camunda form-js](https://bpmn.io/toolkit/form-js/).
- **Multi-tenant SaaS** — each customer gets a different form without a branch, a build or a deploy.
- **Surveys, intake and onboarding flows** — multi-step wizards with conditional branching.
- **Headless APIs** — serve `json_schema` to a React/Vue frontend and validate the same contract server-side.

### Compared to

| | codeforms | Django Forms / WTForms | Pydantic alone | React JSON Schema Form |
|---|---|---|---|---|
| Runtime-definable (no deploy) | ✅ | ❌ | ❌ | ✅ |
| Server-side validation | ✅ | ✅ | ✅ | ❌ |
| HTML rendering | ✅ | ✅ | ❌ | ✅ (frontend only) |
| JSON Schema export | ✅ | ❌ | ⚠️ partial | — (consumes it) |
| Conditional visibility / wizards | ✅ | ❌ | ❌ | ⚠️ limited |
| Framework-agnostic | ✅ | ❌ | ✅ | ❌ |

---

## Installation

```bash
pip install codeforms
```

Or with [uv](https://docs.astral.sh/uv/):

```bash
uv add codeforms
```

Requires Python 3.9+.

## Quick Start

### 1. Define a form

Everything starts with the `Form` class. A form is defined with a name and a list of fields.

```python
from codeforms import Form, TextField, EmailField, NumberField

form = Form(
    name="UserRegistration",
    fields=[
        TextField(name="full_name", label="Full Name", required=True),
        EmailField(name="email", label="Email", required=True),
        NumberField(name="age", label="Age", min_value=18),
    ]
)
```

### 2. Validate submitted data

```python
from codeforms import FormDataValidator

Model = FormDataValidator.create_model(form)
user = Model.model_validate({"full_name": "Ada", "email": "ada@example.com", "age": 36})
```

### 3. Render it

```python
html = form.export("html_bootstrap5", submit=True)["output"]
schema = form.export("json_schema")["output"]
```

### 4. Store it and bring it back

```python
raw = form.to_json()          # persist anywhere: DB, S3, a config repo
form = Form.loads(raw)        # lossless round-trip, including custom field types
```

That last step is the whole point: the form is data, not code.

### The `Form` Class

The `Form` class is the main container for your form structure.

- `id` — Auto-generated UUID.
- `name` — Form name (used in HTML export and validation).
- `fields` — A list of field objects (e.g. `TextField`, `EmailField`). Always returns a **flat** list, even for grouped or stepped forms.
- `content` — The structured list of fields, `FieldGroup`s and `FormStep`s.
- `css_classes` — Optional CSS classes for the `<form>` tag.
- `version` — Form version number.
- `action` — URL the `<form>` is sent to.
- `attributes` — Dictionary of additional HTML attributes for the `<form>` tag, such as `{"method": "post"}`.

> **Backward compatibility:** `Form` accepts both `fields=` and `content=`. Legacy payloads load unchanged, and `.fields` always gives you the flat view.

## Field Types

All fields inherit from `FormFieldBase` and share these common attributes:

- `name` — Field name (maps to `name` in HTML).
- `label` — User-visible label.
- `field_type` — Field type (`FieldType` enum).
- `required` — Whether the field is mandatory.
- `placeholder` — Placeholder text inside the field.
- `default_value` — Default value.
- `help_text` — Help text displayed below the field.
- `css_classes` — CSS classes for the field element.
- `readonly` — Whether the field is read-only.
- `attributes` — Additional HTML attributes for the `<input>` tag.
- `visible_when` — Optional list of `VisibilityRule` (see [Conditional Visibility](#conditional-visibility)).

### Available Fields

- **`TextField`** — Generic text input (`<input type="text">`).
  - `minlength`, `maxlength`: Min/max text length.
  - `pattern`: Regex pattern for validation.
- **`EmailField`** — Email address (`<input type="email">`).
- **`NumberField`** — Numeric value (`<input type="number">`).
  - `min_value`, `max_value`: Allowed value range.
  - `step`: Increment step.
- **`DateField`** — Date picker (`<input type="date">`).
  - `min_date`, `max_date`: Allowed date range.
- **`DateTimeField`**, **`TimeField`** — Date and time, or time of day (`<input type="datetime-local">`, `<input type="time">`).
- **`SelectField`** — Dropdown select (`<select>`).
  - `options`: List of `SelectOption(value="...", label="...")`.
  - `multiple`: Enables multi-select.
  - `min_selected`, `max_selected`: Selection count limits (multi-select only).
  - `dependent_options`: See [Dependent Options](#dependent-options).
- **`RadioField`** — Radio buttons (`<input type="radio">`).
  - `options`: List of `SelectOption`.
  - `inline`: Display options inline.
- **`CheckboxField`** — Single checkbox (`<input type="checkbox">`).
- **`CheckboxGroupField`** — Group of checkboxes.
  - `options`: List of `SelectOption`.
  - `inline`: Display options inline.
- **`FileField`** — File upload (`<input type="file">`).
  - `accept`: Accepted file types (e.g. `"image/*,.pdf"`).
  - `multiple`: Allow multiple file uploads.
  - `max_size`: Maximum size of each file, in bytes.
  - `max_files`: Maximum number of files (with `multiple=True`).
  - See [File Uploads](#file-uploads) for what is checked and where.
- **`HiddenField`** — Hidden field (`<input type="hidden">`).
- **`UrlField`** — URL input (`<input type="url">`).
  - `minlength`, `maxlength`: Min/max text length.
- **`TextareaField`** — Multi-line text (`<textarea>`).
  - `rows`, `minlength`, `maxlength`.
- **`ListField`** — Array of primitive values.
  - `item_type`: Primitive type for each item (`text`, `number`, `email`, `url`, `date`).
  - `min_items`, `max_items`: List size limits.
- **`ObjectListField`** — Array of homogeneous objects validated against nested subfields.
  - `fields`: List of subfields that define each object shape.
  - `min_items`, `max_items`: List size limits.
- **`ContentField`** — Fixed text between fields, in minimal Markdown. It holds no data.
  - `content`: The text.

### Containers

- **`FieldGroup`** — Groups fields into a titled section (`<fieldset>` / `<legend>` in HTML export).
  - `title`, `description`, `fields`.
  - `collapsible`, `collapsed`: Collapsible section metadata for your frontend.
- **`FormStep`** — A wizard step; see [Multi-Step Wizard Forms](#multi-step-wizard-forms).

Fields inside containers are always reachable through the flat `form.fields` view.

### `ObjectListField`

Use `ObjectListField` when a form needs a repeatable list of structured rows, such as parallel approvers, attendees with roles, or line items.

```python
from codeforms import Form, ObjectListField, TextField, CheckboxField

form = Form(
    name="parallel_approvers",
    fields=[
        ObjectListField(
            name="parallel_approvals",
            label="Aprobadores",
            required=True,
            min_items=1,
            max_items=5,
            fields=[
                TextField(name="approver_email", label="Email", required=True),
                TextField(name="label", label="Etiqueta", required=True),
                CheckboxField(name="required", label="Obligatorio"),
            ],
        )
    ],
)
```

Expected submitted value:

```json
{
  "parallel_approvals": [
    {
      "approver_email": "ana@empresa.com",
      "label": "Compras",
      "required": true
    },
    {
      "approver_email": "luis@empresa.com",
      "label": "Finanzas"
    }
  ]
}
```

Validation behavior:

- The top-level field must be a JSON array.
- Each item must be a JSON object.
- Unknown keys inside items are rejected.
- Required nested subfields are enforced.
- Validation errors include nested paths like `parallel_approvals[0].label`.

The HTML of a [strict form](#strict-forms) has buttons to add and remove rows. Common forms do not render an editor for the rows: use a strict form, or the exported `json_schema` from your frontend.

## Data Validation

codeforms offers multiple ways to validate user-submitted data, leveraging Pydantic's validation engine.

### `validate_submission()`

The entry point for a server. It always returns the same keys: `success`, `data` (`None` if there are errors), `errors` and `message`.

```python
from codeforms import validate_submission

result = validate_submission(form, request_data)
if not result["success"]:
    print(result["errors"])  # [{"field": "email", "message": "Invalid email"}]
```

- `step=0` validates only that step of a [wizard](#multi-step-wizard-forms).
- `respect_visibility=True` skips fields hidden by `visible_when`. It is always on for [strict forms](#strict-forms).

### Pydantic models: `FormDataValidator`

`FormDataValidator.create_model` generates a Pydantic model from your form definition. The model of a [strict form](#strict-forms) applies the same rules as `validate_submission()`.

```python
from codeforms import Form, FormDataValidator, TextField, SelectField, SelectOption
from pydantic import ValidationError

# 1. Define your form
form = Form(
    name="MyForm",
    fields=[
        TextField(name="name", label="Name", required=True),
        SelectField(
            name="country",
            label="Country",
            options=[
                SelectOption(value="us", label="United States"),
                SelectOption(value="uk", label="United Kingdom"),
            ]
        )
    ]
)

# 2. Create the validation model
ValidationModel = FormDataValidator.create_model(form)

# 3. Validate incoming data
user_data = {"name": "John", "country": "us"}

try:
    validated = ValidationModel.model_validate(user_data)
    print("Valid!", validated)
except ValidationError as e:
    print("Validation errors:", e.errors())
```

This approach integrates seamlessly with API backends like FastAPI or Flask, since it produces standard Pydantic models.

### Deprecated Functions

These keep working as before in every 1.x version, but emit a `DeprecationWarning`:

| Deprecated | Use |
|---|---|
| `validate_form_data(form, data)` | `validate_submission(form, data)` |
| `validate_form_data_dynamic(form, data, current_step=n)` | `validate_submission(form, data, step=n, respect_visibility=True)` |
| `form.validate_data(data)` | `validate_submission(form, data)`. To keep checking `TextField.pattern`, make the form [strict](#strict-forms) |

## Initial Values

`form.set_default_values(data)` fills the form, for example to edit saved data. It also selects options and checks boxes. Fields missing from `data` are left without a default value; options and checkboxes keep their own selection, except in strict forms, where they are cleared.

## Read-only View

`form.view(data)` returns HTML with the submitted data and no controls, for receipts, approvals or printing (also to PDF, from the browser):

```python
html = form.view(
    result["data"],
    output_format="html_bootstrap5",  # or "html", "html_bootstrap4"
    formatters={"total": lambda value: f"$ {value:,.2f}"},
)
```

It keeps the groups and steps of the form, and shows labels instead of stored values: the label of each option, Yes / No, dates in the format of the [locale](#internationalization-i18n), object lists as tables.

- **It does not make up data.** A field without a value is shown as "—", even if it has a `default_value`; only read-only fields show theirs. An option that no longer exists is shown as it was stored. In a strict form, a checkbox missing from the data is "—" and not "No".
- `HiddenField` and data that does not belong to any field are never shown.
- `show_empty=False` leaves out the fields without a value.
- `respect_visibility=False` also shows the fields hidden by `visible_when`.
- `formatters` receive the value of a field, if it has one, and return text. Use `"items.price"` for a field inside a list. Everything is HTML-escaped.
- Files are shown by name or URL, never by content.

## Exporting Forms

Once your form is defined, you can export it to different formats.

```python
# Export to plain HTML
html_output = form.export('html', submit=True)
print(html_output['output'])

# Export to HTML with Bootstrap 5 classes
bootstrap_output = form.export('html_bootstrap5', submit=True)
print(bootstrap_output['output'])

# Export to JSON
json_output = form.to_json()
print(json_output)

# Export to a Python dictionary
dict_output = form.to_dict()
print(dict_output)
```

### Supported Formats

| Format | Description |
|---|---|
| `html` | Semantic HTML |
| `html_bootstrap4` | HTML with Bootstrap 4 classes |
| `html_bootstrap5` | HTML with Bootstrap 5 classes |
| `json_schema` | [JSON Schema](http://json-schema.org/draft-07/schema#) (draft-07) |
| `json` | JSON representation of the form |
| `dict` | Python dictionary representation |

HTML export can also generate a `<script>` block for basic client-side validation, derived from the same field constraints used on the server — so the two can't drift apart. All rendered values are HTML-escaped.

### Accessibility

The HTML of a [strict form](#strict-forms) works with screen readers and the keyboard:

- The help and the error are read with each field, and the options are grouped under their label.
- On submit, the focus goes to the first error and the number of errors is announced.
- The rows of a list are numbered. Adding or removing one moves the focus.

Set `autocomplete` on fields about the user: `TextField(name="email", label="Email", attributes={"autocomplete": "email"})`.

In a common form, ask for it. The option links the help and groups the options:

```python
form.export("html", accessible=True)
```

Your page is still responsible for its language, its headings and its colors. Fixed texts (`ContentField`) start at `<h3>`, so the page needs an `<h1>` and an `<h2>`.

### JSON Schema Export

Generate a standard [JSON Schema (draft-07)](http://json-schema.org/draft-07/schema#) from any form. The resulting schema is compatible with tools like [Angular Formly](https://formly.dev/) and any JSON Schema validator. To draw the form with React JSON Schema Form, use [`to_rjsf()`](#react-json-schema-form).

```python
import json
from codeforms import (
    Form, TextField, EmailField, NumberField, SelectField, SelectOption,
    CheckboxField, form_to_json_schema,
)

form = Form(
    name="registration",
    fields=[
        TextField(name="name", label="Full Name", required=True, minlength=2, maxlength=100),
        EmailField(name="email", label="Email", required=True),
        NumberField(name="age", label="Age", min_value=18, max_value=120),
        SelectField(
            name="country",
            label="Country",
            required=True,
            options=[
                SelectOption(value="us", label="United States"),
                SelectOption(value="uk", label="United Kingdom"),
            ],
        ),
        CheckboxField(name="terms", label="Accept Terms", required=True),
    ],
)

# Option 1: Direct function call
schema = form_to_json_schema(form)
print(json.dumps(schema, indent=2))

# Option 2: Via form.export()
result = form.export("json_schema")
schema = result["output"]
```

Output:

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "type": "object",
  "title": "registration",
  "properties": {
    "name": {
      "type": "string",
      "minLength": 2,
      "maxLength": 100,
      "title": "Full Name"
    },
    "email": {
      "type": "string",
      "format": "email",
      "title": "Email"
    },
    "age": {
      "type": "number",
      "minimum": 18,
      "maximum": 120,
      "title": "Age"
    },
    "country": {
      "type": "string",
      "enum": ["us", "uk"],
      "title": "Country"
    },
    "terms": {
      "type": "boolean",
      "title": "Accept Terms"
    }
  },
  "required": ["name", "email", "country", "terms"],
  "additionalProperties": false
}
```

#### Field Type Mapping

| codeforms Field | JSON Schema Type | Extra Keywords |
|---|---|---|
| `TextField` | `string` | `minLength`, `maxLength`, `pattern` |
| `EmailField` | `string` (`format: "email"`) | — |
| `NumberField` | `number` | `minimum`, `maximum`, `multipleOf` (if `min_value` is a multiple of `step`) |
| `DateField` | `string` (`format: "date"`) | — |
| `SelectField` | `string` + `enum` | — |
| `SelectField` (`multiple=True`) | `array` of `enum` strings | `minItems`, `maxItems`, `uniqueItems` |
| `RadioField` | `string` + `enum` | — |
| `CheckboxField` | `boolean` | — |
| `CheckboxGroupField` | `array` of `enum` strings | `uniqueItems` |
| `FileField` | `string` (`contentEncoding: "base64"`) | — |
| `FileField` (`multiple=True`) | `array` of base64 strings | — |
| `HiddenField` | `string` | — |
| `UrlField` | `string` (`format: "uri"`) | `minLength`, `maxLength` |
| `TextareaField` | `string` | `minLength`, `maxLength` |
| `ListField` | `array` | `minItems`, `maxItems` |
| `ObjectListField` | `array` of `object` | nested `properties`, nested `required`, `minItems`, `maxItems` |

Field annotations like `label`, `help_text`, `default_value`, and `readonly` map to the JSON Schema keywords `title`, `description`, `default`, and `readOnly` respectively.

Example `ObjectListField` schema:

```json
{
  "type": "array",
  "minItems": 1,
  "items": {
    "type": "object",
    "properties": {
      "approver_email": {
        "type": "string",
        "title": "Email"
      },
      "label": {
        "type": "string",
        "title": "Etiqueta"
      },
      "required": {
        "type": "boolean",
        "title": "Obligatorio"
      }
    },
    "required": ["approver_email", "label"],
    "additionalProperties": false
  }
}
```

Fields inside `FieldGroup` and `FormStep` containers are flattened into the top-level `properties` automatically.

A required field with `visible_when` is not listed in `required`: an `if`/`then` pair makes it required only when it is visible. In a strict form, the same applies to a required field whose `dependent_options` are empty for the chosen value. Conditions that JSON Schema cannot express, such as comparing dates, leave the field optional in the schema; `validate_submission()` still checks them.

```json
"allOf": [
  {
    "if": {"properties": {"country": {"const": "US"}}, "required": ["country"]},
    "then": {"required": ["state"]}
  }
]
```

## Internationalization (i18n)

All validation and export messages are locale-aware. **English** (`en`) and **Spanish** (`es`) are included out of the box, and you can register any additional language at runtime via `register_locale()`.

### Switching Locales

```python
from codeforms import set_locale, get_locale, get_available_locales

print(get_locale())            # "en"
print(get_available_locales()) # ["en", "es"]

set_locale("es")
# All validation messages will now be in Spanish
```

### Registering a Custom Locale

You can add any locale at runtime. Missing keys automatically fall back to English.

```python
from codeforms import register_locale, set_locale

register_locale("pt", {
    "field.required": "Este campo é obrigatório",
    "field.required_named": "O campo {name} é obrigatório",
    "email.invalid": "E-mail inválido",
    "number.min_value": "O valor deve ser maior ou igual a {min}",
    "form.validation_success": "Dados validados com sucesso",
    "form.data_validation_error": "Erro na validação dos dados",
})

set_locale("pt")
```

### Using the Translation Function

The `t()` function translates a message key, with optional interpolation:

```python
from codeforms import t, set_locale

set_locale("en")
print(t("field.required"))                     # "This field is required"
print(t("field.required_named", name="email")) # "The field email is required"

set_locale("es")
print(t("field.required"))                     # "Este campo es requerido"
print(t("text.minlength", min=3))              # "La longitud mínima es 3"
```

### Locale-Aware Validation

All validation functions respect the active locale:

```python
from codeforms import Form, TextField, validate_submission, set_locale

form = Form(
    name="example",
    fields=[TextField(name="name", label="Name", required=True)]
)

set_locale("en")
result = validate_submission(form, {})
print(result["errors"][0]["message"])  # "The field name is required"

set_locale("es")
result = validate_submission(form, {})
print(result["errors"][0]["message"])  # "El campo name es requerido"
```

See [`examples/i18n_usage.py`](examples/i18n_usage.py) for a full working example.

## Dynamic Forms

All dynamic behavior below is **opt-in and additive**: forms without dynamic metadata behave exactly as before, and every new JSON key is optional.

### Conditional Visibility

Fields can be shown or hidden based on the value of other fields using `visible_when`. This is metadata that your frontend can use for dynamic UI, and the backend can respect during validation.

```python
from codeforms import Form, TextField, SelectField, SelectOption, VisibilityRule

form = Form(
    name="address",
    fields=[
        SelectField(
            name="country",
            label="Country",
            required=True,
            options=[
                SelectOption(value="US", label="United States"),
                SelectOption(value="AR", label="Argentina"),
            ],
        ),
        TextField(
            name="state",
            label="State",
            required=True,
            visible_when=[
                VisibilityRule(field="country", operator="equals", value="US"),
            ],
        ),
        TextField(
            name="province",
            label="Province",
            required=True,
            visible_when=[
                VisibilityRule(field="country", operator="equals", value="AR"),
            ],
        ),
    ],
)
```

Supported operators: `equals`, `not_equals`, `in`, `not_in`, `gt`, `gte`, `lt`, `lte`, `contains`, `not_contains`, `is_empty`, `is_not_empty`. All rules must hold; use `VisibilityRule(any_of=[...])` for alternatives.

#### Dynamic Validation

Use `respect_visibility=True` to validate only the fields that are currently visible (strict forms always do):

```python
from codeforms import validate_submission

result = validate_submission(
    form,
    {"country": "US", "state": "California"},
    respect_visibility=True,
)
print(result["success"])  # True — "province" is hidden, so not required
```

#### Checking Visible Fields

```python
visible = form.get_visible_fields({"country": "US"})
print([f.name for f in visible])  # ["country", "state"]
```

See [`examples/conditional_visibility.py`](examples/conditional_visibility.py) for a full working example.

### Dependent Options

Use `DependentOptionsConfig` to define option sets that change based on another field's value:

```python
from codeforms import SelectField, SelectOption, DependentOptionsConfig

city_field = SelectField(
    name="city",
    label="City",
    options=[  # all possible options (for static HTML rendering)
        SelectOption(value="nyc", label="New York City"),
        SelectOption(value="bsas", label="Buenos Aires"),
    ],
    dependent_options=DependentOptionsConfig(
        depends_on="country",
        options_map={
            "US": [SelectOption(value="nyc", label="New York City")],
            "AR": [SelectOption(value="bsas", label="Buenos Aires")],
        },
    ),
)
```

In a [strict form](#strict-forms) this is enforced on the server and the browser only offers the matching options; a required field with no options for the chosen value is skipped. In other forms it is metadata that serializes to JSON for your frontend to consume. See [`examples/dependent_options.py`](examples/dependent_options.py).

## Strict Forms

`Form(strict=True)` makes a form enforce **everything it declares**, on the server and in the browser. It is opt-in: other forms validate and render exactly as before.

```python
from codeforms import validate_submission

result = validate_submission(form, request_data)
result["data"]  # typed values: numbers, booleans, lists
```

`validate_submission()`, the wizard step methods and the model built by `FormDataValidator` all apply the same rules. A strict form checks:

- visibility: a hidden field is neither required nor returned
- patterns, lengths, dates, times, URLs, number steps, number of selected options, and `validation_rules`
- `dependent_options`: only the options that match the other field are valid
- `compare_with`: a value [compared with another field](#comparing-fields)
- the size, number and type of [files](#file-uploads)
- `required` on blank text and unchecked checkboxes; empty optional fields are skipped
- `ObjectListField` rows, one by one
- read-only fields are never returned: they display data, and what a client sends for them is not trusted

HTML export of a strict form renders object lists with add/remove buttons, and `javascript_validation_code` shows or hides fields and displays errors next to each one. Call `window.codeformsValidate[formId]()` to validate from your own code. In a multiple-choice field, read **all** the submitted values (`request.form.getlist(name)` in Flask).

### Comparing Fields

`compare_with` checks a field against another one, on the server and in the browser:

```python
from codeforms import DateField, FieldComparison, Form

form = Form(
    name="loan",
    strict=True,
    fields=[
        DateField(name="start", label="From"),
        DateField(
            name="end",
            label="To",
            compare_with=[FieldComparison(field="start", operator="gte")],
        ),
    ],
)
```

- The operators are `gt`, `gte`, `lt`, `lte`, `equals` and `not_equals`. The error is shown on the field that has the rule; `message` replaces the default text.
- Both fields must be of the same type: number, date, date and time, or time. Texts and emails can only be `equals` or `not_equals`, for example to confirm an email. Otherwise, the form cannot be created.
- If either value is empty or its field is hidden, there is nothing to compare.
- In an `ObjectListField`, each row is compared with its own fields.
- Common forms and the exported JSON Schema do not check it.

## File Uploads

```python
FileField(name="cv", label="CV", accept=".pdf,.docx", max_size=5 * 1024 * 1024)
```

| | Common forms | Strict forms |
|---|---|---|
| `max_size`, `max_files` | server | server and browser |
| `accept` | file picker only | server and browser |

`validate_submission()` takes the file objects of FastAPI, Flask and Django, `bytes`, or base64 text (also as a `data:` URL). With a limit set, anything else is an invalid file. The models of `FormDataValidator` apply these limits only in strict forms.

- **The content is not inspected.** The name and type come from the client, so `accept` prevents mistakes, not attacks. To be sure that a file is what it claims, open it with a library for that format, and never use its name as a path.
- For a type such as `image/*`, a known extension wins over the declared type: `page.html` sent as `image/png` is rejected. Note that `image/*` includes SVG, which can contain scripts.
- Base64 text without `data:` has no type, so `accept` is not checked for it.
- **`max_size` does not limit the request**: the file has already been received when it is checked. Set a limit in your server or proxy too, such as `client_max_body_size` in nginx.

## FastAPI

```bash
pip install "codeforms[fastapi]"
```

`FormDependency` reads the request, validates it with `validate_submission()` and gives you the data. Errors become a 422 response in the usual FastAPI format, without echoing the submitted values.

```python
from fastapi import Depends, FastAPI
from codeforms.fastapi import FormDependency

app = FastAPI()
signup = FormDependency(form)

@app.post("/signup", openapi_extra=signup.openapi_extra)
async def create(data: dict = Depends(signup)):
    return data
```

- It accepts JSON and HTML forms, including multiple choices and files (as `UploadFile`). Any other content type gets a 415.
- `openapi_extra` documents the body in `/docs`. It is optional.
- `FormDependency(form, step=0)` validates one step of a wizard.
- Prefer [strict forms](#strict-forms) for HTML: common forms check less, and may reject optional fields left empty when they have a `default_value`.
- Files are checked after they are received: see [File Uploads](#file-uploads).

To show the form again with its errors, or to choose the form in each request, read the data yourself:

```python
from codeforms.fastapi import read_submission

data = await read_submission(request, form)
result = validate_submission(form, data)
if not result["success"]:
    # a copy: set_default_values() changes the form
    filled = form.model_copy(deep=True).set_default_values(data)
```

HTML forms need `Form(attributes={"method": "post"})` to be sent by POST and, if they have files, `form.export("html", enctype="multipart/form-data")`. See [`examples/fastapi_app.py`](examples/fastapi_app.py).

## Importing Camunda / form-js Forms

`from_formjs()` converts a [form-js](https://bpmn.io/toolkit/form-js/) schema (the `.form` files of Camunda Modeler) into a strict `Form`:

```python
from codeforms import from_formjs

result = from_formjs(schema, locale="es")
if result.form is None:
    for issue in result.errors:
        print(issue.component_id, issue.message)
```

| form-js | codeforms |
|---|---|
| `textfield`, `textarea`, `number`, `checkbox`, `radio` | `TextField` (or `EmailField` / `UrlField`), `TextareaField`, `NumberField`, `CheckboxField`, `RadioField` |
| `datetime` | `DateField`, `DateTimeField` or `TimeField` |
| `select`, `taglist`, `checklist` | `SelectField`, multiple `SelectField`, `CheckboxGroupField` |
| `filepicker` | `FileField` |
| `group`, `dynamiclist` | `FieldGroup`, `ObjectListField` |
| `text`, `separator` | `ContentField`, also inside a `dynamiclist` |
| *Hide if* (FEEL) | `visible_when`: comparisons with fixed values, `and`, `or`, `not()`, `in`, `list contains()`, `count() = 0`, `date()`, `time()` |

The custom properties `placeholder`, `rows` and `type: url` are applied to the field, and `compare_with` [compares it with another one](#comparing-fields): `>= start`, or several separated by commas, with `>`, `>=`, `<`, `<=`, `=` or `!=`, and an optional `compare_message`. The others go to `attributes`. What has no equivalent (tables, HTML, images, dynamic options, other expressions) is reported in `errors`, never silently dropped. The same schema always produces the same form, IDs included.

**Conditions that depend on the version of form-js** are imported with the warning `formjs.condition_null`. For example, with `=n < 5` and `n` empty, FEEL gives `null`: form-js 1.8 shows the field, and 1.15 and 2.3 hide it. codeforms shows it. To get the same result everywhere, write what should happen when it is empty (`=n = null or n < 5`, or `=n != null and n < 5`) and compare dates with `date(d) < date("2026-01-31")`.

### Exporting to form-js

`to_formjs()` does the opposite, so a form can be opened in Camunda Modeler:

```python
import json
from codeforms import to_formjs

result = to_formjs(form)
if result.output is None:
    for issue in result.errors:
        print(issue.key, issue.message)
else:
    with open("order.form", "w", encoding="utf-8") as file:
        json.dump(result.output, file, ensure_ascii=False, indent=2)
```

- **Errors** would change the data or what is shown: custom field types, a condition that FEEL cannot express, a field name with characters other than letters, digits and `_`, or a text that form-js would read as an expression. There is no output.
- **Warnings** are what form-js does not have: hidden fields, steps (exported as groups), `dependent_options`, date limits, the size and number of files, and the minimum and maximum number of rows or options. `validate_submission()` still checks them on the server.

## React JSON Schema Form

`to_rjsf()` gives the two objects that [react-jsonschema-form](https://github.com/rjsf-team/react-jsonschema-form) needs to draw a form:

```python
from codeforms import to_rjsf

result = to_rjsf(form)
payload = {"schema": result.json_schema, "uiSchema": result.ui_schema}
for issue in result.warnings:
    print(issue.key, issue.message)
```

```jsx
<Form schema={schema} uiSchema={uiSchema} validator={validator} omitExtraData onSubmit={send} />
```

- **Use `omitExtraData`.** Without it, rjsf also submits the values of fields that are now hidden.
- **Validate on the server** with `validate_submission()`, on a [strict form](#strict-forms). It accepts the files as rjsf sends them.
- **Use this schema, not the one of `form_to_json_schema()`.** With that one, rjsf always shows conditional fields, checks a required checkbox by itself and converts times to UTC.
- **`warnings`** are what rjsf does not show or check: groups, steps and fixed texts, date limits, the type and size of files, the minimum of an optional list, patterns that only Python accepts, conditions that compare dates, and options that depend on a multiple choice.

It was compared with rjsf 5.24 and 6.11. Fields with `dependent_options` need version 6: in version 5, their labels can be missing or wrong.

## Importing JSON Schema

`from_json_schema()` converts a schema of type `object`, such as the one of a Pydantic model, into a strict `Form`:

```python
from codeforms import from_json_schema

result = from_json_schema(Order.model_json_schema())
if result.form is None:
    for issue in result.errors:
        print(issue.path, issue.message)
```

| JSON Schema | codeforms |
|---|---|
| `string`, with `format` `email`, `uri`, `date`, `date-time` or `time` | `TextField`, `EmailField`, `UrlField`, `DateField`, `DateTimeField`, `TimeField` |
| `number`, `integer` | `NumberField` |
| `boolean` | `CheckboxField` |
| `enum`, `const`, or `oneOf` / `anyOf` of `const` with `title` | `SelectField` |
| `array` of options, of objects, or of texts and numbers | multiple `SelectField`, `ObjectListField`, `ListField` |
| `contentEncoding: base64` | `FileField` |
| `$ref` inside the schema, `allOf`, "this type or `null`" | resolved |
| `if` / `then` with `required`, `dependentRequired` | `visible_when` |

- **Errors** are data that a form cannot hold: objects inside objects, lists inside lists, several types for one property, recursive schemas. There is no form.
- **Warnings** are rules that the form does not check, such as an unknown `format`. Validate the result with your model or schema if they matter.
- A field that is only required under a condition is **shown only in that case**, with a warning.
- A required `boolean` accepts `false`, as in JSON Schema. The checkbox must be checked only with `const: true`.
- A form cannot send an empty required value, so a required text or list must have content even if the schema accepts it empty.

## Multi-Step Wizard Forms

Use `FormStep` to split a form into multiple steps. Each step contains its own fields and can be validated independently.

```python
from codeforms import Form, FormStep, TextField, EmailField, CheckboxField

form = Form(
    name="registration",
    content=[
        FormStep(
            title="Personal Information",
            description="Tell us about yourself",
            content=[
                TextField(name="name", label="Name", required=True),
                EmailField(name="email", label="Email", required=True),
            ],
        ),
        FormStep(
            title="Confirmation",
            content=[
                CheckboxField(name="terms", label="I accept the terms", required=True),
            ],
            validation_mode="on_submit",
        ),
    ],
)
```

### Step Validation

```python
# Validate a single step
result = form.validate_step(0, {"name": "John", "email": "john@example.com"})
print(result["success"])  # True

# Validate all steps at once
result = form.validate_all_steps({
    "name": "John",
    "email": "john@example.com",
    "terms": True,
})
print(result["success"])  # True
```

### Wizard Helpers

```python
steps = form.get_steps()       # List[FormStep]
fields = form.fields           # Flat list of all fields across all steps
```

### HTML Export

Wizard forms export with `data-wizard="true"` on the `<form>` tag. Each step renders as a `<section data-step="true">` (not `<fieldset>`), so you can wire up your own step navigation in JavaScript.

See [`examples/wizard_form.py`](examples/wizard_form.py) for a full working example.

## Custom Field Types

You can create your own field types by subclassing `FormFieldBase` and registering them with `register_field_type()`. Custom fields integrate seamlessly with forms, JSON serialization, validation, and HTML export.

### Defining a Custom Field

```python
from codeforms import FormFieldBase, register_field_type

class PhoneField(FormFieldBase):
    field_type: str = "phone"       # unique string identifier
    country_code: str = "+1"

class RatingField(FormFieldBase):
    field_type: str = "rating"
    min_rating: int = 1
    max_rating: int = 5

register_field_type(PhoneField)
register_field_type(RatingField)
```

### Using Custom Fields in Forms

```python
from codeforms import Form, TextField

form = Form(
    name="feedback",
    fields=[
        TextField(name="name", label="Name", required=True),
        PhoneField(name="phone", label="Phone", country_code="+54"),
        RatingField(name="score", label="Score", max_rating=10),
    ],
)
```

### JSON Roundtrip

Custom fields serialize and deserialize automatically (as long as the field type is registered before deserialization):

```python
import json

json_str = form.to_json()
restored = Form.loads(json_str)

assert isinstance(restored.fields[1], PhoneField)
assert restored.fields[1].country_code == "+54"
```

### Listing Registered Types

```python
from codeforms import get_registered_field_types

for name, classes in sorted(get_registered_field_types().items()):
    print(f"{name}: {[c.__name__ for c in classes]}")
```

See [`examples/custom_fields.py`](examples/custom_fields.py) for a full working example.

---

## Compatibility Guarantees

From 1.0, codeforms follows [semantic versioning](https://semver.org/). No 1.x version will break:

- **Saved forms.** A form serialized by an older version loads unchanged. New keys are additive and optional. The tests load a form saved by 0.2.4 and check its validation and HTML.
- **The public API**: what you can import from `codeforms` and `codeforms.fastapi`. Other modules, and names that start with `_`, are internal.
- **Common forms.** They validate and render as before. New rules are opt-in, through `strict=True` or new attributes.
- **Deprecated functions.** `validate_form_data()`, `validate_form_data_dynamic()` and `Form.validate_data()` [keep working](#deprecated-functions), with a `DeprecationWarning`.

These can change in a minor version:

- The text of the messages, and the ids and classes of the HTML of strict forms and `form.view()`. The `code` of import and export issues does not change.
- Fixes that make a form enforce what it declares, or an export match it. The [changelog](CHANGELOG.md) lists them.

## Examples

| Example | Shows |
|---|---|
| [`basic_usage.py`](examples/basic_usage.py) | Defining, validating and exporting a form |
| [`conditional_visibility.py`](examples/conditional_visibility.py) | `visible_when` rules and dynamic validation |
| [`dependent_options.py`](examples/dependent_options.py) | Option sets driven by another field |
| [`wizard_form.py`](examples/wizard_form.py) | Multi-step forms and per-step validation |
| [`custom_fields.py`](examples/custom_fields.py) | Registering your own field types |
| [`pydantic_to_form.py`](examples/pydantic_to_form.py) | A form from a Pydantic model, and back |
| [`read_only_view.py`](examples/read_only_view.py) | The data of an order, without controls |
| [`react_jsonschema_form.py`](examples/react_jsonschema_form.py) | The schema and `uiSchema` for React |
| [`fastapi_app.py`](examples/fastapi_app.py) | A FastAPI app with an HTML form and a JSON endpoint |
| [`i18n_usage.py`](examples/i18n_usage.py) | Locales and custom translations |

## Roadmap

- [x] Internationalization (`en` / `es` / runtime-registered locales)
- [x] Custom field type registry
- [x] Conditional visibility, dependent options, multi-step wizards
- [x] JSON Schema (draft-07) export
- [x] Export to react-jsonschema-form (`uiSchema`)
- [x] Accessible HTML export
- [ ] Tailwind support
- [x] FastAPI integration (`FormDependency`)
- [ ] Django bridge (convert to/from a Django `Form`)
- [x] Import from and export to Camunda / form-js schemas
- [ ] FEEL expressions and `{{templates}}` in form-js properties, evaluated with the submitted data (labels, default values, limits, `readonly`, options, accepted file types). Today only *Hide if* accepts them; elsewhere the import asks for a fixed value
- [x] Import **from** JSON Schema
- [x] Read-only view of the submitted data
- [ ] PDF export

See the [changelog](CHANGELOG.md) for what changed in each version.

## Development

```bash
# Install in editable mode with dev extras
pip install -e ".[dev]"

# Run the test suite
pytest -q

# Lint and format
ruff check . --fix
ruff format .
```

CI runs `ruff check`, `ruff format --check` and the tests on Python 3.9 to 3.14. The tests of the browser code need Chrome and are skipped without it.

## Contributing

Issues and pull requests are welcome. Please add tests for any behavior change, and keep the compatibility guarantees above in mind.

## License

MIT — see [LICENSE](LICENSE).

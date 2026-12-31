# Changelog

Full notes for each version are in the [GitHub releases](https://github.com/jpmanson/codeforms/releases).

## 1.3.0 — 2026-12-31

### Added

- `compare_with` compares a field with another one, for example an end date with a start date. Strict forms check it on the server and in the browser, also between the fields of a row.
- `from_formjs()` and `to_formjs()` read and write it as the custom properties `compare_with` (`>= start`) and `compare_message`.

## 1.2.1 — 2026-12-30

### Fixed

- In a common form, a required `CheckboxGroupField` could only be submitted with every option checked. Now one is enough: the generated JavaScript and the server check it.

## 1.2.0 — 2026-12-30

### Added

- Accessible HTML in strict forms. Screen readers read the help and the error of each field, only the controls with an error are marked, rows are numbered, and adding or removing a row moves the focus.
- `form.export("html", accessible=True)` links the help and groups the options of a common form. Without it, the HTML does not change.
- Strict forms render the `autocomplete`, `inputmode` and `aria-*` attributes of text fields and selects.

### Changed

- In a strict form, an error is updated when the field changes, without waiting for the next submit.

## 1.1.0 — 2026-12-30

### Added

- `to_rjsf()` exports a form to [react-jsonschema-form](https://github.com/rjsf-team/react-jsonschema-form): the JSON Schema and the `uiSchema`, with conditional fields and dependent options.

### Fixed

- The JSON Schema was invalid if a condition with `in` or `not_in` had repeated values.

## 1.0.0 — 2026-12-30

The API is stable: see the [compatibility guarantees](README.md#compatibility-guarantees). There are no changes in behavior since 0.10.0.

- The deprecated functions `validate_form_data()`, `validate_form_data_dynamic()` and `Form.validate_data()` stay in 1.x.
- The tests check a form saved by 0.2.4.

## 0.10.0 — 2026-12-30

### Added

- `form.view(data)` renders the submitted data as read-only HTML, for receipts and approvals.

## 0.9.1 — 2026-12-29

### Added

- `from_formjs()` warns when a condition can give a different result depending on the version of form-js (`formjs.condition_null`).
- `from_formjs()` reads `date()`, `time()` and `date and time()` in conditions.

### Fixed

- `to_formjs()` wrote conditions that compare dates as text. form-js 1.x cannot evaluate them and always showed the field. Files exported with 0.8.0 or 0.9.0 that have those conditions must be exported again.

## 0.9.0 — 2026-12-29

### Added

- `FileField` has `max_size` (bytes per file) and `max_files`. `validate_submission()` enforces them in every form; the browser, in strict forms.
- The JSON Schema of a strict form includes the limits of its files, and `from_json_schema()` imports them.

### Changed

- **Strict forms enforce `accept`**, on the server and in the browser. Until now it was only a hint for the file picker.
- In strict forms, a `FileField` with `multiple=True` always returns a list, one without it rejects several files, and a file input left empty counts as empty with any framework.

## 0.8.0 — 2026-12-29

### Added

- `to_formjs()` exports a form as a Camunda / form-js schema, the inverse of `from_formjs()`.
- `from_formjs()` imports conditions inside a list that use fields of the same row (`this.field`), `count(field) = 0`, and the default value of dates.

### Changed

- `from_formjs()` removes redundant rules from the imported conditions.

## 0.7.0 — 2026-12-29

### Added

- `from_json_schema()` imports a JSON Schema, such as the one of a Pydantic model, as a strict form.
- `validation_rules` of type `gt` and `lt`, for exclusive limits in strict forms.

### Changed

- The JSON Schema of a strict form includes its `validation_rules` (`pattern`, lengths and limits), and `const: true` for a required checkbox.

## 0.6.0 — 2026-12-29

### Added

- FastAPI integration, with the `codeforms[fastapi]` extra: `FormDependency` validates JSON and HTML forms, and `read_submission()` reads them without validating.

### Fixed

- `Form.action` and `Form.attributes` are included in the HTML export. They were declared but never reached the `<form>` tag.

## 0.5.1 — 2026-12-29

### Added

- `py.typed`: type checkers now use the annotations of the library.

### Fixed

- JSON Schema: `multipleOf` is only used when `min_value` is a multiple of `step`. Steps are counted from the minimum, so with `min_value=1` and `step=2` the schema rejected 1, 3 and 5.
- JSON Schema: `step=0` no longer produces an invalid schema.

## 0.5.0 — 2026-12-29

### Added

- `validate_submission()` is the single entry point for validation, with `step` and `respect_visibility`. Its result always has the same keys.
- Strict forms enforce `dependent_options` and number steps, on the server and in the browser.
- `FormDataValidator.create_model()` applies the rules of strict forms.
- `default_value` and `set_default_values()` select options and check boxes.

### Deprecated

- `validate_form_data()`, `validate_form_data_dynamic()` and `Form.validate_data()`. Use `validate_submission()`.

### Fixed

- JSON Schema requires a field with `visible_when` only when it is visible.
- Strict forms count each line break once in length limits.
- The browser evaluates `visible_when` inside object list rows.

## 0.4.1 — 2026-12-29

### Fixed

- `FormDataValidator.create_model()` raised `NameError`.
- `EmailField` did not accept a `default_value`.
- `validate_data()` failed on optional fields left empty.
- Strict rules were only applied by `validate_submission()`.
- `from_formjs()` lost static text inside lists, raised on malformed components and could take exponential time on some conditions.

### Removed

- `codeforms.forms.FormDataModel`, which did not work.

## 0.4.0 — 2026-12-29

### Added

- `from_formjs()` imports Camunda / form-js forms.
- Strict forms: `Form(strict=True)` and `validate_submission()`.
- `DateTimeField`, `TimeField` and `ContentField`.
- Visibility operators `gte`, `lte`, `contains`, `not_contains`, and `any_of`.

### Fixed

- `Form.loads()` changed the dict it received.

## 0.3.0 — 2026-08-27

### Security

- The HTML export escapes labels, values, options and attributes.

### Fixed

- Client-side validation is generated for Bootstrap 4 and 5, and works with any field name.

## 0.2.4 — 2026-08-27

### Fixed

- `TextareaField` renders a real `<textarea>`, with its size and length attributes.
- Hidden fields render without a wrapper.

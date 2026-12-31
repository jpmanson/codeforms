function (config) {
  "use strict";

  function isEmpty(value) {
    if (value === null || value === undefined) return true;
    if (Array.isArray(value)) return value.length === 0;
    return typeof value === "string" && value.trim() === "";
  }

  // Mismos tipos que validate_submission: número, booleano, lista o texto
  function parse(field, elements) {
    if (field.type === "checkbox" && !field.multiple) {
      return elements.length > 0 && elements[0].checked;
    }
    if (field.type === "radio") {
      var chosen = elements.filter(function (el) { return el.checked; })[0];
      return chosen ? chosen.value : null;
    }
    if (field.multiple) {
      if (elements.length && elements[0].tagName === "SELECT") {
        return Array.from(elements[0].selectedOptions).map(function (o) { return o.value; });
      }
      return elements.filter(function (el) { return el.checked; })
        .map(function (el) { return el.value; });
    }
    var el = elements[0];
    if (!el) return null;
    if (field.type === "object-list") {
      try { return JSON.parse(el.value || "[]"); } catch (e) { return []; }
    }
    if (field.type === "number") {
      if (el.validity && el.validity.badInput) return NaN;
      return el.value === "" ? null : Number(el.value);
    }
    return el.value === "" ? null : el.value;
  }

  function holds(rule, values) {
    if (rule.any_of && rule.any_of.length) {
      return rule.any_of.some(function (alternative) { return holds(alternative, values); });
    }
    var value = values[rule.field];
    if (value === undefined) value = null;
    var comparable = value !== null && typeof value === typeof rule.value;
    switch (rule.operator) {
      case "equals": return value === rule.value;
      case "not_equals": return value !== rule.value;
      case "in": return (rule.value || []).indexOf(value) !== -1;
      case "not_in": return (rule.value || []).indexOf(value) === -1;
      case "gt": return comparable && value > rule.value;
      case "gte": return comparable && value >= rule.value;
      case "lt": return comparable && value < rule.value;
      case "lte": return comparable && value <= rule.value;
      case "contains": return [].concat(value).indexOf(rule.value) !== -1;
      case "not_contains": return [].concat(value).indexOf(rule.value) === -1;
      case "is_empty": return isEmpty(value);
      case "is_not_empty": return !isEmpty(value);
      default: return true;
    }
  }

  // Opciones que se pueden elegir según otro campo; null si no depende de ninguno
  function available(field, values) {
    if (!field.optionsMap) return null;
    var seen = {};
    var result = [];
    [].concat(values[field.dependsOn]).forEach(function (parent) {
      if (parent === null || parent === undefined) return;
      var key = String(parent);
      if (!Object.prototype.hasOwnProperty.call(field.optionsMap, key)) return;
      field.optionsMap[key].forEach(function (option) {
        if (Object.prototype.hasOwnProperty.call(seen, option.value)) return;
        seen[option.value] = true;
        result.push(option);
      });
    });
    return result;
  }

  // Deja solo las opciones disponibles. Conserva lo elegido si todavía se puede elegir.
  function applyOptions(options, elements) {
    var first = elements[0];
    if (!options || !first) return;
    var key = JSON.stringify(options);
    if (first.cfOptions === key) return;
    first.cfOptions = key;
    if (first.tagName === "SELECT") {
      var chosen = Array.from(first.selectedOptions).map(function (o) { return o.value; });
      var values = options.map(function (option) { return option.value; });
      Array.from(first.options).forEach(function (option) {
        if (option.value !== "" || first.multiple || values.indexOf("") !== -1) option.remove();
      });
      options.forEach(function (option) {
        var isChosen = chosen.indexOf(option.value) !== -1;
        first.add(new Option(option.label, option.value, false, isChosen));
      });
      return;
    }
    elements.forEach(function (el) {
      var option = options.filter(function (o) { return o.value === el.value; })[0];
      var item = el.closest(".form-check");
      if (!option) el.checked = false;
      else item.querySelector("label").textContent = option.label;
      item.style.display = option ? "" : "none";
    });
  }

  // Un campo oculto cuenta como vacío para los que dependen de él
  function visibleValues(fields, elementsOf) {
    var all = {};
    fields.forEach(function (field) { all[field.name] = parse(field, elementsOf(field)); });
    var visible = Object.keys(all);
    for (var i = 0; i <= fields.length; i++) {
      var shown = {};
      visible.forEach(function (name) { shown[name] = all[name]; });
      var current = fields.filter(function (field) {
        return field.visibleWhen.every(function (rule) { return holds(rule, shown); });
      }).map(function (field) { return field.name; });
      if (current.join("\n") === visible.join("\n")) break;
      visible = current;
    }
    var values = {};
    visible.forEach(function (name) { values[name] = all[name]; });
    return values;
  }

  // Cambiar las opciones de un campo puede cambiar su valor, y con él otros campos
  function settle(fields, elementsOf) {
    var values = visibleValues(fields, elementsOf);
    for (var i = 0; i <= fields.length; i++) {
      fields.forEach(function (field) {
        applyOptions(available(field, values), elementsOf(field));
      });
      var next = visibleValues(fields, elementsOf);
      var isStable = JSON.stringify(next) === JSON.stringify(values);
      values = next;
      if (isStable) break;
    }
    return values;
  }

  function check(field, value, values) {
    if (typeof value === "number" && isNaN(value)) return config.messages.number;
    if (isEmpty(value) || (value === false && field.required)) {
      // Sin opciones para lo elegido en el otro campo no hay nada que completar
      var options = available(field, values);
      return field.required && (!options || options.length) ? field.requiredMessage : null;
    }
    if (field.type === "email" && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(value)) {
      return config.messages.email;
    }
    if (field.type === "url" && !/^https?:\/\//.test(value)) return config.messages.url;
    for (var i = 0; i < field.checks.length; i++) {
      var rule = field.checks[i];
      var failed = false;
      switch (rule.type) {
        case "min": failed = Number(value) < Number(rule.value); break;
        case "max": failed = Number(value) > Number(rule.value); break;
        case "step":
          var steps = (Number(value) - rule.base) / rule.value;
          // Más allá de la precisión del navegador, lo controla el servidor
          failed = Math.abs(steps) < 1e9 && Math.abs(steps - Math.round(steps)) > 1e-6;
          break;
        case "gt": failed = Number(value) <= Number(rule.value); break;
        case "lt": failed = Number(value) >= Number(rule.value); break;
        case "mindate": failed = value < rule.value; break;
        case "maxdate": failed = value > rule.value; break;
        case "minlength": case "mincount": failed = value.length < Number(rule.value); break;
        case "maxlength": case "maxcount": failed = value.length > Number(rule.value); break;
        case "regex":
          // Un patrón que solo entiende Python lo controla el servidor
          try { failed = !new RegExp(rule.value).test(value); } catch (e) { failed = false; }
      }
      if (failed) return rule.message;
    }
    for (var j = 0; j < field.comparisons.length; j++) {
      if (!compares(field, value, field.comparisons[j], values)) {
        return field.comparisons[j].message;
      }
    }
    return null;
  }

  // Sin el otro valor no hay nada que comparar
  function compares(field, value, rule, values) {
    var limit = values[rule.field];
    if (isEmpty(limit) || (typeof limit === "number" && isNaN(limit))) return true;
    if (field.type === "time" || field.type === "datetime-local") {
      value = withSeconds(value);
      limit = withSeconds(limit);
    }
    return holds({field: "value", operator: rule.operator, value: limit}, {value: value});
  }

  // Como texto, "10:00" sería menor que "10:00:00"
  function withSeconds(value) {
    return /(^|T)\d\d:\d\d$/.test(value) ? value + ":00" : value;
  }

  // El tipo se controla solo cuando es seguro: el resto lo controla el servidor, porque
  // cada sistema informa tipos distintos para un mismo archivo
  function checkFiles(limits, files) {
    if (limits.maxFiles !== null && files.length > limits.maxFiles) return limits.messages.maxFiles;
    var isSure = limits.accept.length > 0 && limits.accept.every(function (token) {
      return token[0] === "." || /^(image|audio|video)\/\*$/.test(token);
    });
    var hasTypes = limits.accept.some(function (token) { return token[0] !== "."; });
    for (var i = 0; i < files.length; i++) {
      var file = files[i];
      if (limits.maxSize !== null && file.size > limits.maxSize) return limits.messages.maxSize;
      if (!isSure || (hasTypes && !file.type)) continue;
      var isAccepted = limits.accept.some(function (token) {
        if (token[0] === ".") return file.name.toLowerCase().slice(-token.length) === token;
        return file.type.toLowerCase().indexOf(token.slice(0, -1)) === 0;
      });
      if (!isAccepted) return limits.messages.accept;
    }
    return null;
  }

  function attach(form) {
    if (form.getAttribute("data-cf-strict")) return;
    form.setAttribute("data-cf-strict", "attached");

    var wrappers = {};
    form.querySelectorAll("[data-cf-field]").forEach(function (wrapper) {
      wrappers[wrapper.getAttribute("data-cf-field")] = wrapper;
    });

    function elementsOf(field) {
      return Array.from(form.elements).filter(function (el) { return el.name === field.name; });
    }

    // Un solo aviso para lectores de pantalla: con uno por campo se leerían todos juntos
    var announcer = document.createElement("div");
    announcer.setAttribute("role", "alert");
    announcer.style.cssText = "position:absolute;width:1px;height:1px;overflow:hidden;" +
      "clip-path:inset(50%);white-space:nowrap";
    form.appendChild(announcer);

    // ``target`` es el control con el error; sin él, son todos los del campo
    function showError(wrapper, message, target) {
      var box = wrapper && wrapper.querySelector(".cf-error");
      if (!box) return;
      box.textContent = message || "";
      box.hidden = !message;
      var list = wrapper.querySelector("[data-cf-list]");
      wrapper.querySelectorAll("[aria-invalid]").forEach(function (el) {
        el.removeAttribute("aria-invalid");
        if (list) el.removeAttribute("aria-describedby");
      });
      if (!message) return;
      if (list) {
        if (!target) return;
        target.setAttribute("aria-invalid", "true");
        target.setAttribute("aria-describedby", box.id);
        return;
      }
      var group = wrapper.querySelector('[role="radiogroup"]');
      (group ? [group] : wrapper.querySelectorAll("input, select, textarea")).forEach(function (el) {
        el.setAttribute("aria-invalid", "true");
      });
    }

    function refresh() {
      var values = settle(config.fields, elementsOf);
      config.fields.forEach(function (field) {
        var wrapper = wrappers[field.name];
        if (!wrapper || !field.visibleWhen.length) return;
        var isVisible = field.name in values;
        wrapper.hidden = !isVisible;
        wrapper.style.display = isVisible ? "" : "none";
        wrapper.querySelectorAll("input, select, textarea, button").forEach(function (el) {
          // Un control deshabilitado no se envía
          if (!isVisible && !el.disabled) {
            el.disabled = true;
            el.setAttribute("data-cf-hidden", "");
          } else if (isVisible && el.hasAttribute("data-cf-hidden")) {
            el.disabled = false;
            el.removeAttribute("data-cf-hidden");
          }
        });
        if (!isVisible) showError(wrapper, null);
      });
      form.querySelectorAll("fieldset").forEach(function (group) {
        var inside = Array.from(group.querySelectorAll("[data-cf-field]"));
        var isVisible = !inside.length || inside.some(function (el) { return !el.hidden; });
        group.style.display = isVisible ? "" : "none";
      });
      return values;
    }

    function setUpList(field) {
      var list = wrappers[field.name].querySelector("[data-cf-list]");
      var store = list.querySelector('input[type="hidden"]');
      var rows = list.querySelector("[data-cf-rows]");
      var template = list.querySelector("template");
      var counter = 0;

      function controls(row, sub) {
        return Array.from(row.querySelectorAll("[data-cf-sub]")).filter(function (el) {
          return el.getAttribute("data-cf-sub") === sub.name;
        });
      }

      // Muestra lo que corresponde en la fila y devuelve los valores visibles
      function refreshRow(row) {
        var values = settle(field.fields, function (sub) { return controls(row, sub); });
        row.querySelectorAll("[data-cf-cell]").forEach(function (cell) {
          cell.style.display = cell.getAttribute("data-cf-cell") in values ? "" : "none";
        });
        return values;
      }

      function save() {
        store.value = JSON.stringify(Array.from(rows.children).map(function (row) {
          var data = {};
          var values = refreshRow(row);
          field.fields.forEach(function (sub) {
            var value = values[sub.name];
            if (typeof value === "number" && isNaN(value)) value = "?";
            // Un entero más grande pierde dígitos como número: se envía como se escribió
            else if (Math.abs(value) > Number.MAX_SAFE_INTEGER && sub.type === "number") {
              value = controls(row, sub)[0].value;
            }
            if (!isEmpty(value)) data[sub.name] = value;
          });
          return data;
        }));
      }

      // Los botones y los campos se llaman igual en todas las filas: el número las distingue
      function nameRows() {
        Array.from(rows.children).forEach(function (row, index) {
          var name = config.messages.row.replace("{number}", index + 1);
          var remove = row.querySelector("[data-cf-remove]");
          row.setAttribute("aria-label", name);
          if (remove) remove.setAttribute("aria-label", remove.textContent + ": " + name);
        });
      }

      function addRow(data) {
        var row = template.content.firstElementChild.cloneNode(true);
        var suffix = "_" + counter++;
        row.querySelectorAll("[id]").forEach(function (el) { el.id += suffix; });
        row.querySelectorAll("label[for]").forEach(function (el) { el.htmlFor += suffix; });
        field.fields.forEach(function (sub) {
          if (!data || !(sub.name in data)) return;
          var el = controls(row, sub)[0];
          var value = data[sub.name];
          if (!el) return;
          if (el.type === "checkbox") el.checked = value === true || value === "true";
          else if (el.multiple) {
            Array.from(el.options).forEach(function (option) {
              option.selected = [].concat(value).map(String).indexOf(option.value) !== -1;
            });
          } else el.value = value;
        });
        if (field.readonly) {
          row.querySelectorAll("input, select, textarea").forEach(function (el) { el.disabled = true; });
        }
        rows.appendChild(row);
      }

      list.cfErrors = function () {
        var found = null;
        Array.from(rows.children).forEach(function (row, index) {
          var values = refreshRow(row);
          field.fields.forEach(function (sub) {
            if (sub.readonly || !(sub.name in values)) return;
            var error = check(sub, values[sub.name], values);
            if (error && !found) {
              found = {message: (index + 1) + ": " + error, target: controls(row, sub)[0]};
            }
          });
        });
        return found;
      };

      var initial;
      try { initial = JSON.parse(store.value || "[]"); } catch (e) { initial = []; }
      if (Array.isArray(initial)) initial.forEach(addRow);
      nameRows();
      save();

      list.addEventListener("click", function (event) {
        var remove = event.target.closest("[data-cf-remove]");
        var add = event.target.closest("[data-cf-add]");
        if (!remove && !add) return;
        var target;
        if (remove) {
          var row = remove.closest("[data-cf-row]");
          var near = row.nextElementSibling || row.previousElementSibling;
          target = (near || list).querySelector(near ? "[data-cf-remove]" : "[data-cf-add]");
          row.remove();
        } else {
          addRow(null);
        }
        nameRows();
        save();
        recheck();
        // Sin esto, al quitar la fila con el botón se pierde el foco
        if (add) target = firstControl(rows.lastElementChild);
        if (target) target.focus();
      });
      rows.addEventListener("input", save);
      rows.addEventListener("change", save);
    }

    function firstControl(container) {
      var controls = container.querySelectorAll("input:not([type=hidden]), select, textarea, button");
      return Array.from(controls).filter(function (el) {
        return !el.disabled && el.getClientRects().length > 0;
      })[0];
    }

    // {message, target} o null
    function errorOf(field, values) {
      if (field.readonly) return null;
      var message = check(field, values[field.name], values);
      if (!message && field.type === "object-list") {
        return wrappers[field.name].querySelector("[data-cf-list]").cfErrors();
      }
      if (!message && field.type === "file") {
        var input = elementsOf(field)[0];
        message = input ? checkFiles(field.files, Array.from(input.files)) : null;
      }
      return message ? {message: message} : null;
    }

    // Al corregir un campo, su error se actualiza sin esperar al próximo envío
    function recheck() {
      var values = refresh();
      config.fields.forEach(function (field) {
        var wrapper = wrappers[field.name];
        var box = wrapper && wrapper.querySelector(".cf-error");
        if (!box || box.hidden || !(field.name in values)) return;
        var error = errorOf(field, values);
        showError(wrapper, error && error.message, error && error.target);
      });
    }

    function validate() {
      var values = refresh();
      var firstInvalid = null;
      var count = 0;
      config.fields.forEach(function (field) {
        var wrapper = wrappers[field.name];
        if (!(field.name in values) || !wrapper || field.type === "content") return;
        var error = errorOf(field, values);
        showError(wrapper, error && error.message, error && error.target);
        if (!error) return;
        count++;
        if (!firstInvalid) firstInvalid = error.target || firstControl(wrapper);
        if (!firstInvalid) firstInvalid = wrapper;
      });
      // Vacío primero: el mismo texto dos veces no se vuelve a leer
      announcer.textContent = "";
      if (firstInvalid) {
        setTimeout(function () {
          announcer.textContent = config.messages.summary.replace("{count}", count);
        }, 50);
        firstInvalid.focus();
      }
      return !firstInvalid;
    }

    config.fields.forEach(function (field) {
      if (field.type === "object-list" && wrappers[field.name]) setUpList(field);
    });
    form.addEventListener("input", refresh);
    form.addEventListener("change", recheck);
    form.addEventListener("submit", function (event) {
      if (!validate()) {
        event.preventDefault();
        event.stopPropagation();
      }
    });
    form.cfValidate = validate;
    refresh();
  }

  function start() {
    var form = document.getElementById(config.id);
    if (form) attach(form);
  }

  // Misma función pública que los formularios comunes
  window.codeformsValidate = window.codeformsValidate || {};
  window.codeformsValidate[config.id] = function () {
    start();
    var form = document.getElementById(config.id);
    return form ? form.cfValidate() : false;
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
}

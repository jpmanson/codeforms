"""Condiciones FEEL de form-js expresadas como reglas de visibilidad.

Cubre lo que se usa para mostrar u ocultar campos: comparaciones con valores fijos,
``and``, ``or``, ``not(...)``, ``campo in ("a", "b")`` y ``list contains(campo, "a")``.
Dentro de una lista, ``this.campo`` es el campo de la misma fila.

``visible_unless`` lee una expresión y ``hidden_unless`` la escribe.
"""

import json
import re
from datetime import date, time
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from codeforms.fields import VisibilityRule

# Regla en forma normal: todas las cláusulas deben cumplirse, y de cada una alguna regla
Clauses = List[List[VisibilityRule]]

_TOKENS = re.compile(
    r'\s*(?:(?P<number>-?\d+(?:\.\d+)?)|(?P<string>"(?:[^"\\]|\\.)*")'
    r"|(?P<contains>list\s+contains\b)|(?P<name>(?:this\.)?[A-Za-z_]\w*)|(?P<op><=|>=|!=|[=<>(),]))"
)
_FLIPPED = {"<": ">", ">": "<", "<=": ">=", ">=": "<=", "=": "=", "!=": "!="}
_OPERATORS = {"=": "equals", "!=": "not_equals", ">": "gt", ">=": "gte", "<": "lt", "<=": "lte"}
_SYMBOLS = {name: symbol for symbol, name in _OPERATORS.items()}
_NEED_VALUE = {"equals", "gt", "gte", "lt", "lte", "in", "contains"}
_OPPOSITE = {"=": "!=", "!=": "=", ">": "<=", "<=": ">", "<": ">=", ">=": "<"}
_WORDS = {"true": True, "false": False, "null": None}
# Límites para que una expresión ajena no agote la memoria ni la pila
_MAX_TOKENS = 2000
_MAX_DEPTH = 50
_MAX_CLAUSES = 256
_KEYWORDS = {"and", "or", "not", "in", *_WORDS}


class FeelError(ValueError):
    """La expresión no se puede traducir. ``key`` y ``token`` arman el mensaje."""

    def __init__(self, key: str, token: str = ""):
        super().__init__(f"{key} {token}".strip())
        self.key = key
        self.token = token


def visible_unless(expression: str, in_list: bool = False) -> List[VisibilityRule]:
    """Reglas que se cumplen cuando ``expression`` no es verdadera. Dentro de una lista
    solo puede usar campos de la fila."""
    tree = _Parser(expression, in_list).parse()
    return [
        clause[0] if len(clause) == 1 else VisibilityRule(any_of=clause)
        for clause in _simplify(_clauses(tree, True, negated=True))
    ]


def _simplify(clauses: Clauses) -> Clauses:
    """Quita lo que ya dicen otras cláusulas: "no está vacío y (es mayor a 5 o está vacío)"
    es "es mayor a 5"."""
    filled = {
        clause[0].field
        for clause in clauses
        if len(clause) == 1 and clause[0].operator == "is_not_empty"
    }
    result: Clauses = []
    for clause in clauses:
        rules: List[VisibilityRule] = []
        for rule in clause:
            is_false = rule.operator == "is_empty" and rule.field in filled
            if rule not in rules and not (is_false and len(clause) > 1):
                rules.append(rule)
        rules = rules or clause[:1]  # no se puede cumplir: el campo no se muestra
        if rules not in result:
            result.append(rules)
    # De a una: dos cláusulas equivalentes se implican entre sí y tiene que quedar una
    kept: Clauses = []
    for clause in result:
        if not any(_implies(other, clause) for other in kept):
            kept = [other for other in kept if not _implies(clause, other)] + [clause]
    return kept


def _implies(clause: List[VisibilityRule], other: List[VisibilityRule]) -> bool:
    """Si cada regla de ``clause`` está en ``other`` o tiene allí un "no está vacío"."""
    filled = {rule.field for rule in other if rule.operator == "is_not_empty"}
    return all(
        rule in other or (rule.field in filled and _needs_value(rule))
        for rule in clause
    )


def _needs_value(rule: VisibilityRule) -> bool:
    values = rule.value if isinstance(rule.value, list) else [rule.value]
    # Una casilla sin marcar vale False: comparar con eso no indica que haya un valor
    return rule.operator in _NEED_VALUE and not any(
        value is None or value == "" or isinstance(value, bool) for value in values
    )


def hidden_unless(
    rules: List[VisibilityRule], kinds: Dict[str, type], prefix: str = ""
) -> Optional[str]:
    """Expresión que es verdadera cuando no se cumplen ``rules``; vacía si se cumplen
    siempre y None si no se puede escribir. ``kinds`` es el tipo del valor de cada campo:
    str, float, bool o list.

    Nunca da null, como pasa al comparar tipos distintos o un campo vacío: según su
    versión, form-js lo toma como verdadero o como falso.
    """
    parts = [_negation(rule, kinds, prefix) for rule in rules]
    if None in parts:
        return None
    return _join("or", [part for part in parts if part])


def _join(operator: str, parts: List[str]) -> str:
    # Sin paréntesis, form-js lee "a in (0) or b" como "a in ((0) or b)"
    if len(parts) == 1:
        return parts[0]
    return f" {operator} ".join(
        f"({part})" if re.search(" (or|and|in) ", part) else part for part in parts
    )


def _negation(
    rule: VisibilityRule, kinds: Dict[str, type], prefix: str
) -> Optional[str]:
    if rule.any_of:
        parts = [_negation(item, kinds, prefix) for item in rule.any_of]
        if None in parts:
            return None
        return _join("and", parts) if all(parts) else ""

    name, operator, value = prefix + rule.field, rule.operator, rule.value
    kind = kinds[rule.field]
    is_multiple = kind is list
    is_blank, is_filled = f"{name} = null", f"{name} != null"
    if kind is str:
        is_blank, is_filled = f'{is_blank} or {name} = ""', f'{is_filled} and {name} != ""'
    elif is_multiple:
        is_blank += f" or count({name}) = 0"
        is_filled += f" and count({name}) != 0"

    if operator in ("in", "not_in"):
        values = value or []
        fixed = [_write(item, kind) for item in values if item not in (None, "")]
        if None in fixed or is_multiple:
            return None
        listed = f"{name} in ({', '.join(fixed)})"
        has_blank = len(fixed) < len(values)
        if operator == "not_in":
            parts = [listed] if fixed else []
            return _join("or", parts + ([is_blank] if has_blank else []))
        if not values:
            return None  # no se muestra nunca
        parts = [f"{name} = null or not({listed})"] if fixed and not has_blank else []
        if fixed and has_blank:
            parts = [f"not({listed})"]
        return _join("and", parts + ([is_filled] if has_blank else []))
    if operator == "is_empty" or (operator == "equals" and value in (None, "")):
        return is_filled
    if operator == "is_not_empty" or (operator == "not_equals" and value in (None, "")):
        return is_blank
    if operator not in (*_SYMBOLS, "contains", "not_contains"):
        return ""  # un operador desconocido no oculta el campo

    text = _write(value, str if is_multiple else kind)
    if text is None:
        return None
    if is_multiple:
        if operator == "contains":
            return f"{name} = null or not(list contains({name}, {text}))"
        if operator == "not_contains":
            return f"{name} != null and list contains({name}, {text})"
        return None
    # En un campo de un solo valor, contener es ser igual
    operator = {"contains": "equals", "not_contains": "not_equals"}.get(
        operator, operator
    )
    opposite = f"{name} {_OPPOSITE[_SYMBOLS[operator]]} {text}"
    if operator in ("equals", "not_equals"):
        return opposite
    return f"{name} = null or {opposite}"


def _write(value: Any, kind: type) -> Optional[str]:
    """Un valor fijo como se escribe en FEEL, o None si no es del tipo del campo."""
    if isinstance(value, bool):
        return str(value).lower() if kind is bool else None
    if isinstance(value, (int, float)):
        return format(Decimal(str(value)), "f") if kind is float else None
    if isinstance(value, (date, time)):  # datetime es un date
        value = value.isoformat()
    if isinstance(value, str) and kind is str:
        return json.dumps(value, ensure_ascii=False)
    return None


def referenced_fields(rules: List[VisibilityRule]) -> List[str]:
    names: List[str] = []
    for rule in rules:
        names += referenced_fields(rule.any_of) if rule.any_of else [rule.field]
    return list(dict.fromkeys(names))


class _Parser:
    def __init__(self, expression: str, in_list: bool = False):
        self.in_list = in_list
        text = expression.strip()
        text = text[1:] if text.startswith("=") else text
        self.tokens: List[Tuple[str, str]] = []
        position = 0
        text = text.rstrip()
        while position < len(text):
            match = _TOKENS.match(text, position)
            if not match:
                raise FeelError("feel.unexpected", text[position:].strip()[:20])
            self.tokens.append((match.lastgroup, match.group(match.lastgroup)))
            position = match.end()
            if len(self.tokens) > _MAX_TOKENS:
                raise FeelError("feel.too_complex")
        self.index = 0
        self.depth = 0

    def parse(self) -> tuple:
        tree = self._or()
        if self.index < len(self.tokens):
            raise FeelError("feel.unexpected", self.tokens[self.index][1])
        return tree

    def _peek(self) -> str:
        """Texto del próximo símbolo; vacío si es un literal de texto o no hay más."""
        if self.index >= len(self.tokens) or self.tokens[self.index][0] == "string":
            return ""
        return self.tokens[self.index][1]

    def _next(self, expected: str = "") -> Tuple[str, str]:
        if self.index >= len(self.tokens):
            raise FeelError("feel.end")
        token = self.tokens[self.index]
        if expected and (token[0] == "string" or token[1] != expected):
            raise FeelError("feel.unexpected", token[1])
        self.index += 1
        return token

    def _or(self) -> tuple:
        self.depth += 1
        if self.depth > _MAX_DEPTH:
            raise FeelError("feel.too_complex")
        items = [self._and()]
        while self._peek() == "or":
            self._next()
            items.append(self._and())
        self.depth -= 1
        return items[0] if len(items) == 1 else ("or", items)

    def _and(self) -> tuple:
        items = [self._term()]
        while self._peek() == "and":
            self._next()
            items.append(self._term())
        return items[0] if len(items) == 1 else ("and", items)

    def _term(self) -> tuple:
        if self._peek() == "not":
            self._next()
            self._next("(")
            tree = self._or()
            self._next(")")
            return ("not", tree)
        if self._peek() == "(":
            self._next()
            tree = self._or()
            self._next(")")
            return tree
        if self.index < len(self.tokens) and self.tokens[self.index][0] == "contains":
            self._next()
            self._next("(")
            name = self._field()
            self._next(",")
            value = self._literal(self._next())
            self._next(")")
            return ("contains", name, value)
        following = self.tokens[self.index + 1 : self.index + 2]
        if self._peek() == "count" and following and following[0][1] == "(":
            self._next()
            self._next("(")
            name = self._field()
            self._next(")")
            operator, size = self._next()[1], self._next()[1]
            if operator not in ("=", "!=") or size != "0":
                raise FeelError("feel.unexpected", f"count {operator} {size}")
            return ("compare", name, operator, "")  # sin nada elegido
        return self._comparison()

    def _comparison(self) -> tuple:
        left = self._next()
        operator = self._peek()
        if operator == "in":
            self._next()
            self._next("(")
            values = [self._literal(self._next())]
            while self._peek() == ",":
                self._next()
                values.append(self._literal(self._next()))
            self._next(")")
            return ("in", self._name(left), values)
        if operator not in _OPERATORS:
            return ("compare", self._name(left), "=", True)  # un sí/no suelto
        self._next()
        right = self._next()
        if not self._is_name(left):
            left, right, operator = right, left, _FLIPPED[operator]
        value = self._literal(right)
        if operator not in ("=", "!=") and (value is None or isinstance(value, bool)):
            raise FeelError("feel.ordering")
        return ("compare", self._name(left), operator, value)

    def _field(self) -> str:
        return self._name(self._next())

    @staticmethod
    def _is_name(token: Tuple[str, str]) -> bool:
        return token[0] == "name" and token[1] not in _KEYWORDS

    def _name(self, token: Tuple[str, str]) -> str:
        if not self._is_name(token):
            raise FeelError("feel.unexpected", token[1])
        own = token[1].startswith("this.")
        if self.in_list and not own:  # sin "this." es un campo de afuera de la lista
            raise FeelError("feel.outside", token[1])
        return token[1][len("this.") :] if own else token[1]

    @staticmethod
    def _literal(token: Tuple[str, str]) -> Any:
        kind, text = token
        if kind == "string":
            try:
                return json.loads(text)
            except ValueError:
                raise FeelError("feel.unexpected", text)
        if kind == "number":
            return float(text) if "." in text else int(text)
        if text in _WORDS:
            return _WORDS[text]
        raise FeelError("feel.unexpected", text)


def _clauses(tree: tuple, truth: bool, negated: bool) -> Clauses:
    """Cláusulas para "``tree`` vale ``truth``", o para que no valga eso con ``negated``.

    En FEEL comparar con un campo vacío da null, que no es ni verdadero ni falso: "no es
    verdadero" incluye el campo vacío y "es falso" no.
    """
    kind = tree[0]
    if kind == "not":
        return _clauses(tree[1], not truth, negated)
    if kind in ("and", "or"):
        parts = [_clauses(item, truth, negated) for item in tree[1]]
        # "and" es verdadero si lo son todos y falso si lo es alguno; negar lo invierte
        if ((kind == "and") == truth) != negated:
            return [clause for part in parts for clause in part]
        result: Clauses = [[]]
        for part in parts:
            # Cada "o" entre condiciones compuestas multiplica las cláusulas
            if len(result) * len(part) > _MAX_CLAUSES:
                raise FeelError("feel.too_complex")
            result = [left + right for left in result for right in part]
        return result

    holds = truth != negated
    name = tree[1]
    if kind == "contains":
        operator = "contains" if holds else "not_contains"
        return [[VisibilityRule(field=name, operator=operator, value=tree[2])]]
    if kind == "in":
        operator = "in" if holds else "not_in"
        return [[VisibilityRule(field=name, operator=operator, value=tree[2])]]

    _, _, symbol, value = tree
    if not holds:
        symbol = _OPPOSITE[symbol]
    if value is None or (value == "" and symbol in ("=", "!=")):
        operator = "is_empty" if symbol == "=" else "is_not_empty"
        return [[VisibilityRule(field=name, operator=operator)]]
    rule = VisibilityRule(field=name, operator=_OPERATORS[symbol], value=value)
    if negated and symbol not in ("=", "!="):
        return [[rule, VisibilityRule(field=name, operator="is_empty")]]
    return [[rule]]

"""Condiciones FEEL de form-js expresadas como reglas de visibilidad.

Cubre lo que se usa para mostrar u ocultar campos: comparaciones con valores fijos,
``and``, ``or``, ``not(...)``, ``campo in ("a", "b")`` y ``list contains(campo, "a")``.
"""

import json
import re
from typing import Any, List, Tuple

from codeforms.fields import VisibilityRule

# Regla en forma normal: todas las cláusulas deben cumplirse, y de cada una alguna regla
Clauses = List[List[VisibilityRule]]

_TOKENS = re.compile(
    r'\s*(?:(?P<number>-?\d+(?:\.\d+)?)|(?P<string>"(?:[^"\\]|\\.)*")'
    r"|(?P<contains>list\s+contains\b)|(?P<name>[A-Za-z_]\w*)|(?P<op><=|>=|!=|[=<>(),]))"
)
_FLIPPED = {"<": ">", ">": "<", "<=": ">=", ">=": "<=", "=": "=", "!=": "!="}
_OPERATORS = {"=": "equals", "!=": "not_equals", ">": "gt", ">=": "gte", "<": "lt", "<=": "lte"}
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


def visible_unless(expression: str) -> List[VisibilityRule]:
    """Reglas que se cumplen cuando ``expression`` no es verdadera."""
    tree = _Parser(expression).parse()
    return [
        clause[0] if len(clause) == 1 else VisibilityRule(any_of=clause)
        for clause in _clauses(tree, True, negated=True)
    ]


def referenced_fields(rules: List[VisibilityRule]) -> List[str]:
    names: List[str] = []
    for rule in rules:
        names += referenced_fields(rule.any_of) if rule.any_of else [rule.field]
    return list(dict.fromkeys(names))


class _Parser:
    def __init__(self, expression: str):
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
        return token[1]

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

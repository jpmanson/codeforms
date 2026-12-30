"""Condiciones FEEL de form-js expresadas como reglas de visibilidad.

Cubre lo que se usa para mostrar u ocultar campos: comparaciones con valores fijos,
``and``, ``or``, ``not(...)``, ``campo in ("a", "b")`` y ``list contains(campo, "a")``.
Dentro de una lista, ``this.campo`` es el campo de la misma fila.

``visible_unless`` lee una expresión, ``hidden_unless`` la escribe y ``null_source`` dice si
puede dar null.
"""

import json
import operator
import re
from datetime import date, datetime, time
from decimal import Decimal
from itertools import product
from typing import Any, Dict, List, Optional, Set, Tuple

from codeforms.fields import VisibilityRule

# Regla en forma normal: todas las cláusulas deben cumplirse, y de cada una alguna regla
Clauses = List[List[VisibilityRule]]

_TOKENS = re.compile(
    r'\s*(?:(?P<number>-?\d+(?:\.\d+)?)|(?P<string>"(?:[^"\\]|\\.)*")'
    r"|(?P<contains>list\s+contains\b)|(?P<name>(?:this\.)?[A-Za-z_]\w*)|(?P<op><=|>=|!=|[=<>(),]))"
)
_FLIPPED = {"<": ">", ">": "<", "<=": ">=", ">=": "<=", "=": "=", "!=": "!="}
_OPERATORS = {
    "=": "equals",
    "!=": "not_equals",
    ">": "gt",
    ">=": "gte",
    "<": "lt",
    "<=": "lte",
}
_SYMBOLS = {name: symbol for symbol, name in _OPERATORS.items()}
_NEED_VALUE = {"equals", "gt", "gte", "lt", "lte", "in", "contains"}
_OPPOSITE = {"=": "!=", "!=": "=", ">": "<=", "<=": ">", "<": ">=", ">=": "<"}
_WORDS = {"true": True, "false": False, "null": None}
# Límites para que una expresión ajena no agote la memoria ni la pila
_MAX_TOKENS = 2000
_MAX_DEPTH = 50
_MAX_CLAUSES = 256
_MAX_CASES = 5000
# form-js 1.x falla al comparar fechas como texto: hay que convertirlas
_CASTS = {date: "date", datetime: "date and time", time: "time"}
_KEYWORDS = {"and", "or", "not", "in", *_WORDS}


class OptionText(str):
    """El valor de una opción: ``nivel = 1`` se compara con "1", como al importarla."""


class DateText(str):
    """Una fecha sin convertir."""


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


def null_source(
    expression: str, kinds: Dict[str, type], nullable: Set[str], in_list: bool = False
) -> Optional[str]:
    """Un campo por el que ``expression`` puede dar null, o None si nunca lo da.

    Pasa al comparar tipos distintos o un campo vacío. ``kinds`` es el tipo del valor de
    cada campo, como en ``hidden_unless``, y ``nullable`` los que valen null sin completar.
    """
    tree = _Parser(expression, in_list).parse()
    for name in _orderings(tree):
        if kinds[name] is DateText:
            return name  # form-js 1.x falla con cualquier valor
    if tree[0] == "not" and tree[1][0] in ("compare", "cast"):
        return None  # así todas las versiones toman null como falso
    literals: Dict[str, List[Any]] = {}
    _collect(tree, literals)
    cases = {
        name: _samples(kinds[name], values, name in nullable)
        for name, values in literals.items()
    }
    sources: List[str] = []
    for name, samples in cases.items():
        for sample in samples:
            _evaluate(tree, {name: sample}, sources, only=name)
    if not sources:
        return None
    size = 1
    for samples in cases.values():
        size *= len(samples)
    if size > _MAX_CASES:  # demasiados casos: mejor avisar de más
        return sources[0]
    for values in product(*cases.values()):
        sources = []
        if _evaluate(tree, dict(zip(cases, values)), sources) is None:
            return sources[0]
    return None


def _orderings(tree: tuple) -> List[str]:
    """Los campos que se comparan por orden sin convertirlos."""
    if tree[0] == "not":
        return _orderings(tree[1])
    if tree[0] in ("and", "or"):
        return [found for item in tree[1] for found in _orderings(item)]
    is_ordering = tree[0] == "compare" and tree[2] not in ("=", "!=")
    return [tree[1]] if is_ordering else []


def _collect(tree: tuple, literals: Dict[str, List[Any]]) -> None:
    """Los campos de la expresión, con los valores que se comparan con cada uno."""
    if tree[0] == "not":
        _collect(tree[1], literals)
    elif tree[0] in ("and", "or"):
        for item in tree[1]:
            _collect(item, literals)
    else:
        values = literals.setdefault(tree[1], [])
        last = tree[-1] if len(tree) > 2 else None
        values += last if isinstance(last, list) else [last]


def _samples(kind: type, literals: List[Any], nullable: bool) -> List[Any]:
    """Valores que alcanzan para probar todos los resultados de las comparaciones."""
    samples: List[Any] = [None] if nullable else []
    if kind is bool:
        return samples + [True, False]
    if kind is list:
        texts = sorted({str(value) for value in literals if value is not None})
        return samples + [[], texts] + [[text] for text in texts]
    if kind is float:
        numbers = sorted({v for v in literals if type(v) in (int, float)}) or [0]
        between = [(a + b) / 2 for a, b in zip(numbers, numbers[1:])]
        return samples + [numbers[0] - 1, *numbers, *between, numbers[-1] + 1]
    texts = sorted({_text(value) for value in literals if value is not None})
    return samples + [kind(v) for v in sorted({"", *texts, *(f"{v}~" for v in texts)})]


def _evaluate(
    tree: tuple, values: Dict[str, Any], sources: List[str], only: str = ""
) -> Optional[bool]:
    """El resultado en FEEL: True, False o None. Agrega a ``sources`` los campos cuya
    comparación da null. ``only`` se limita a las comparaciones de ese campo."""
    kind = tree[0]
    if kind == "not":
        result = _evaluate(tree[1], values, sources, only)
        return None if result is None else not result
    if kind in ("and", "or"):
        results = [_evaluate(item, values, sources, only) for item in tree[1]]
        if (kind == "or") in results:
            return kind == "or"
        return None if None in results else kind == "and"
    if only and tree[1] != only:
        return False
    result = _compare(tree, values[tree[1]])
    if result is None:
        sources.append(tree[1])
    return result


def _family(value: Any) -> type:
    if isinstance(value, str):
        return str
    return float if type(value) in (int, float) else type(value)


def _text(value: Any) -> Any:
    return str(value).lower() if isinstance(value, bool) else str(value)


def _compare(tree: tuple, value: Any) -> Optional[bool]:
    kind = tree[0]
    if kind == "bare":
        return value if isinstance(value, bool) else None
    if kind == "count":
        return (
            (value == []) == (tree[2] == "=") if value is not None else tree[2] != "="
        )
    if kind == "contains":
        items = value if isinstance(value, list) else [value]
        return None if value is None else str(tree[2]) in items
    if kind == "in":
        if isinstance(value, OptionText):
            return value in [_text(item) for item in tree[2]]
        return any(_family(value) is _family(v) and value == v for v in tree[2])
    symbol, literal = tree[2:]
    if symbol in ("=", "!=") and (value is None or literal is None):
        return (value is literal) == (symbol == "=")
    if value is None or literal is None:
        return None
    if isinstance(value, OptionText):
        value, literal = str(value), _text(literal)
    if _family(value) is not _family(literal):
        return None
    return {
        "=": operator.eq,
        "!=": operator.ne,
        ">": operator.gt,
        ">=": operator.ge,
        "<": operator.lt,
        "<=": operator.le,
    }[symbol](value, literal)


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
    str, float, bool, list, date, datetime o time.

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
    if kind is str or kind in _CASTS:
        is_blank, is_filled = (
            f'{is_blank} or {name} = ""',
            f'{is_filled} and {name} != ""',
        )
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
    symbol = _OPPOSITE[_SYMBOLS[operator]]
    if operator in ("equals", "not_equals"):
        return f"{name} {symbol} {text}"
    opposite = f"{name} {symbol} {text}"
    if kind in _CASTS:
        if not _is_date(kind, json.loads(text)):
            return None
        cast = _CASTS[kind]
        opposite = f"{cast}({name}) {symbol} {cast}({text})"
    return f"{name} = null or {opposite}"


def _is_date(kind: Any, text: str) -> bool:
    try:
        return bool(kind.fromisoformat(text))
    except ValueError:
        return False


def _write(value: Any, kind: type) -> Optional[str]:
    """Un valor fijo como se escribe en FEEL, o None si no es del tipo del campo."""
    if isinstance(value, bool):
        return str(value).lower() if kind is bool else None
    if isinstance(value, (int, float)):
        return format(Decimal(str(value)), "f") if kind is float else None
    if isinstance(value, (date, time)):  # datetime es un date
        value = value.isoformat()
    if isinstance(value, str) and (kind is str or kind in _CASTS):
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
            return ("count", name, operator)
        return self._comparison()

    def _comparison(self) -> tuple:
        cast, left = self._operand()
        operator = self._peek()
        if cast and operator not in _OPERATORS:
            raise FeelError("feel.unexpected", _CASTS[cast])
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
            return ("bare", self._name(left))  # un sí/no suelto
        self._next()
        other, right = self._operand()
        if cast is not other:
            raise FeelError("feel.unexpected", _CASTS[cast or other])
        if not self._is_name(left):
            left, right, operator = right, left, _FLIPPED[operator]
        value = self._literal(right)
        if operator not in ("=", "!=") and (value is None or isinstance(value, bool)):
            raise FeelError("feel.ordering")
        if cast:
            if not isinstance(value, str) or not _is_date(cast, value):
                raise FeelError("feel.unexpected", str(value))
            return ("cast", self._name(left), operator, value)
        return ("compare", self._name(left), operator, value)

    def _operand(self) -> Tuple[Any, Tuple[str, str]]:
        """Un campo o un valor, y el tipo al que lo convierte ``date(...)`` y similares."""
        ahead = [text for _, text in self.tokens[self.index : self.index + 4]]
        for cast, name in _CASTS.items():
            words = [*name.split(), "("]
            if ahead[: len(words)] == words:
                self.index += len(words)
                operand = self._next()
                self._next(")")
                return cast, operand
        return None, self._next()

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

    if kind == "bare":
        symbol, value = "=", True
    elif kind == "count":
        symbol, value = tree[2], ""  # sin nada elegido
    else:
        symbol, value = tree[2:]
    if not holds:
        symbol = _OPPOSITE[symbol]
    if value is None or (value == "" and symbol in ("=", "!=")):
        operator = "is_empty" if symbol == "=" else "is_not_empty"
        return [[VisibilityRule(field=name, operator=operator)]]
    rule = VisibilityRule(field=name, operator=_OPERATORS[symbol], value=value)
    if negated and symbol not in ("=", "!="):
        return [[rule, VisibilityRule(field=name, operator="is_empty")]]
    return [[rule]]

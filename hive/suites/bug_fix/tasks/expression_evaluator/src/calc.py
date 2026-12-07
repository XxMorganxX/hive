"""A small evaluator for arithmetic expressions, meant to agree with Python's own rules.

Supported: integers and decimals, + - * / // % **, unary + and -, and parentheses.
Operator precedence and associativity follow Python's: ** binds tightest and groups
to the right, then the unary signs, then * / // %, then binary + and -, which group
to the left. Results are ints when every operation keeps them ints, as in Python
(/ always gives a float).
"""

from tokens import Token, tokenize


class _Parser:
    def __init__(self, tokens: list[Token]):
        self._tokens = tokens
        self._index = 0

    def _peek(self) -> Token:
        return self._tokens[self._index]

    def _take(self) -> Token:
        token = self._tokens[self._index]
        self._index += 1
        return token

    def _accept(self, *operators: str) -> str | None:
        token = self._peek()
        if token.kind == "op" and token.text in operators:
            self._index += 1
            return token.text
        return None

    def parse(self):
        value = self._sum()
        if self._peek().kind != "end":
            token = self._peek()
            raise ValueError(f"unexpected {token.text!r} at {token.position}")
        return value

    def _sum(self):
        value = self._product()
        while (operator := self._accept("+", "-")) is not None:
            right = self._product()
            value = value + right if operator == "+" else value - right
        return value

    def _product(self):
        value = self._power()
        while (operator := self._accept("*", "/", "//", "%")) is not None:
            right = self._power()
            if operator == "*":
                value = value * right
            elif operator == "/":
                value = value / right
            elif operator == "//":
                value = value // right
            else:
                value = value % right
        return value

    def _power(self):
        base = self._signed()
        if self._accept("**") is not None:
            # Right-associative: 2 ** 3 ** 2 is 2 ** (3 ** 2).
            exponent = self._power()
            return base**exponent
        return base

    def _signed(self):
        operator = self._accept("+", "-")
        if operator is not None:
            value = self._signed()
            return -value if operator == "-" else +value
        return self._atom()

    def _atom(self):
        token = self._take()
        if token.kind == "number":
            return float(token.text) if "." in token.text else int(token.text)
        if token.kind == "op" and token.text == "(":
            value = self._sum()
            if self._accept(")") is None:
                raise ValueError(f"missing ')' at {self._peek().position}")
            return value
        raise ValueError(f"unexpected {token.text or 'end of input'!r} at {token.position}")


def evaluate(expression: str):
    """The value of an arithmetic expression, as Python would compute it."""
    return _Parser(tokenize(expression)).parse()

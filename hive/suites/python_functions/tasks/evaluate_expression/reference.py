import re

TOKEN = re.compile(r"\s*(\d+|[-+*/%^()])")


def _tokenize(expression: str) -> list[str]:
    tokens = TOKEN.findall(expression)
    tokens.append("")  # end marker
    return tokens


def _divide(left: int, right: int) -> int:
    quotient = abs(left) // abs(right)
    return quotient if (left < 0) == (right < 0) else -quotient


class _Parser:
    def __init__(self, expression: str) -> None:
        self.tokens = _tokenize(expression)
        self.position = 0

    def peek(self) -> str:
        return self.tokens[self.position]

    def take(self) -> str:
        token = self.tokens[self.position]
        self.position += 1
        return token

    def sum(self) -> int:
        value = self.product()
        while self.peek() in ("+", "-"):
            operator = self.take()
            right = self.product()
            value = value + right if operator == "+" else value - right
        return value

    def product(self) -> int:
        value = self.unary()
        while self.peek() in ("*", "/", "%"):
            operator = self.take()
            right = self.unary()
            if operator == "*":
                value *= right
            elif operator == "/":
                value = _divide(value, right)
            else:
                value -= right * _divide(value, right)
        return value

    def unary(self) -> int:
        if self.peek() in ("-", "+"):
            operator = self.take()
            value = self.unary()
            return -value if operator == "-" else value
        return self.power()

    def power(self) -> int:
        base = self.atom()
        if self.peek() == "^":
            self.take()
            return base ** self.power()
        return base

    def atom(self) -> int:
        token = self.take()
        if token == "(":
            value = self.sum()
            self.take()  # ")"
            return value
        return int(token)


def evaluate_expression(expression: str) -> int:
    return _Parser(expression).sum()

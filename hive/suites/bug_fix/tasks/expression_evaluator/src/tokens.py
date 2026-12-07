"""Tokenizer for the arithmetic expressions calc.evaluate understands."""

from dataclasses import dataclass

OPERATORS = ("**", "//", "+", "-", "*", "/", "%", "(", ")")


@dataclass(frozen=True)
class Token:
    kind: str  # "number", "op" or "end"
    text: str
    position: int


def tokenize(expression: str) -> list[Token]:
    """Split an expression into number and operator tokens, ending with an "end" token.

    Numbers are decimal integers or decimals with a point ("3", "2.5", ".5", "4.").
    Whitespace separates tokens and is otherwise ignored. Any other character raises
    ValueError.
    """
    tokens: list[Token] = []
    index = 0
    while index < len(expression):
        char = expression[index]
        if char.isspace():
            index += 1
            continue
        if char.isdigit() or char == ".":
            start = index
            while index < len(expression) and (expression[index].isdigit() or expression[index] == "."):
                index += 1
            text = expression[start:index]
            if text == "." or text.count(".") > 1:
                raise ValueError(f"bad number {text!r} at {start}")
            tokens.append(Token("number", text, start))
            continue
        # Longest operator first, so "**" is not read as two "*".
        for operator in OPERATORS:
            if expression.startswith(operator, index):
                tokens.append(Token("op", operator, index))
                index += len(operator)
                break
        else:
            raise ValueError(f"unexpected character {char!r} at {index}")
    tokens.append(Token("end", "", len(expression)))
    return tokens

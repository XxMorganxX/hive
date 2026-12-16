import re
from fractions import Fraction

_UNIT_MS = {"d": 86400000, "h": 3600000, "m": 60000, "s": 1000, "ms": 1}
_CLOCK = re.compile(r"(\d+)(?::(\d\d))?:(\d\d)(?:\.(\d{1,3}))?")
_UNIT_TERM = re.compile(r"(?:\d+(?:\.\d+)?(?:ms|[dhms]))+")
_COMPONENT = re.compile(r"(\d+(?:\.\d+)?)(ms|[dhms])")


def _term_ms(term: str) -> Fraction:
    clock = _CLOCK.fullmatch(term)
    if clock:
        first, middle, last, fraction = clock.groups()
        if middle is None:
            hours, minutes = 0, int(first)
        else:
            hours, minutes = int(first), int(middle)
        seconds = Fraction(int(last)) + (Fraction(int(fraction), 10 ** len(fraction)) if fraction else 0)
        return (hours * 3600 + minutes * 60 + seconds) * 1000
    if not _UNIT_TERM.fullmatch(term):
        raise ValueError(term)
    return sum((Fraction(number) * _UNIT_MS[unit] for number, unit in _COMPONENT.findall(term)), Fraction(0))


def duration_expression_to_ms(text: str) -> int:
    text = text.strip()
    sign = 1
    if text.startswith("-"):
        sign, text = -1, text[1:].lstrip()
    pieces = re.split(r"\s*([+-])\s*", text)
    total = sign * _term_ms(pieces[0])
    for operator, term in zip(pieces[1::2], pieces[2::2]):
        total += _term_ms(term) if operator == "+" else -_term_ms(term)
    assert total.denominator == 1
    return int(total)

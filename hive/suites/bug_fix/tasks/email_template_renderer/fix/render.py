"""Filling in the HTML email templates with order and customer data.

A template marks a value with {{name}}. Such values are escaped for HTML, so whatever a
customer typed is displayed exactly as typed and can never add markup: & < > " and '
become the entities &amp; &lt; &gt; &quot; and &#x27;, and every other character is
left alone. {{{name}}} (three braces) inserts a value that is already trusted HTML,
such as a rendered order table, without escaping it.
"""

import re

# Spaces just inside the braces are allowed: {{ name }} is the same as {{name}}.
_PLACEHOLDER = re.compile(r"\{\{\{\s*(\w+)\s*\}\}\}|\{\{\s*(\w+)\s*\}\}")

# "&" must be replaced first: replacing it later would also hit the "&" that starts
# every entity the other replacements inserted.
_ENTITIES = (
    ("&", "&amp;"),
    ("<", "&lt;"),
    (">", "&gt;"),
    ('"', "&quot;"),
    ("'", "&#x27;"),
)


def escape_html(text: str) -> str:
    """Escape text for use in HTML element content or a quoted attribute value."""
    for character, entity in _ENTITIES:
        text = text.replace(character, entity)
    return text


def _as_text(value) -> str:
    return "" if value is None else str(value)


def render(template: str, values: dict) -> str:
    """Fill in every placeholder in template from values.

    A name that is missing from values, or whose value is None, renders as nothing.
    Other values are converted with str() first, so 3 renders as "3". Text outside the
    placeholders is copied unchanged.
    """

    def substitute(match: re.Match) -> str:
        raw_name, escaped_name = match.groups()
        if raw_name is not None:
            return _as_text(values.get(raw_name))
        return escape_html(_as_text(values.get(escaped_name)))

    return _PLACEHOLDER.sub(substitute, template)

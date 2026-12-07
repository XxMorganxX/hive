"""Rendering the shop's order emails from templates.

A template is HTML with placeholders such as {{ customer }} or {{ note | trim | truncate:40 }}.
The template's own text is trusted and copied unchanged. Each placeholder is replaced as follows:

1. Look up the name in the context. A missing name gives the empty string; any other value is
   converted with str().
2. Pass the text through the placeholder's filters, left to right (filters.py describes them).
   Filters always work on the text itself, as the customer typed it.
3. HTML-escape the result of the last filter (&, <, >, " and ' become entities, exactly as
   html.escape does), so that it displays exactly as that text in the customer's mail client.
   The one exception is a placeholder whose filters include `safe`: its text is trusted HTML
   and is inserted without escaping.
"""

import html
import re

from filters import apply_filter

PLACEHOLDER = re.compile(r"\{\{(.*?)\}\}")


def render(template: str, context: dict) -> str:
    """The email `template` with every placeholder replaced, using the values in `context`."""
    return PLACEHOLDER.sub(lambda match: _render_placeholder(match.group(1), context), template)


def _render_placeholder(expression: str, context: dict) -> str:
    name, *filter_specs = [part.strip() for part in expression.split("|")]
    value = context.get(name, "")
    text = str(value)
    for spec in filter_specs:
        text = apply_filter(text, spec)
    if any(spec.partition(":")[0].strip() == "safe" for spec in filter_specs):
        return text
    return html.escape(text)

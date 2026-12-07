"""Renderers. The HTML renderer is the default and is re-exported here."""

from .html import Html as HtmlRenderer

__all__ = ["HtmlRenderer"]

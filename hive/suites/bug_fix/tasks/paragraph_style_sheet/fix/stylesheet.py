"""Named paragraph styles for the document editor.

Every style sheet starts with one style, "Normal", which has a value for every property (see
DEFAULTS). Any other style is *based on* exactly one existing style, as in a word processor:

- A style shows its own value for each property it sets itself, and its base style's value
  (as the base style shows it *now*) for every property it does not set. So a later change to
  a base style shows through in every style based on it, directly or through a chain of
  styles, except where one of those styles sets that property itself.
- Setting a property on a style changes that style only, and anything based on it. It never
  changes the style's base, or styles based on the same base.
- Clearing a property on a style makes the style stop setting it, so it follows its base style
  again. Clearing a property on "Normal" puts it back to its value in DEFAULTS. Clearing a
  property a style does not set changes nothing.
"""

DEFAULTS = {"font": "serif", "size": 11, "bold": False, "italic": False, "align": "left"}


class Style:
    def __init__(self, properties: dict, base: "Style | None" = None) -> None:
        self.base = base
        # Only the properties this style sets itself; the rest come from the base style.
        self.properties = properties

    def shown(self) -> dict:
        """The value this style shows for every property."""
        if self.base is None:
            return {**DEFAULTS, **self.properties}
        return {**self.base.shown(), **self.properties}


class StyleSheet:
    def __init__(self) -> None:
        self.styles = {"Normal": Style({})}

    def define(self, name: str, base_name: str) -> None:
        """Add a style called `name` based on the existing style `base_name`. It sets nothing
        itself yet, so it shows exactly what its base style shows."""
        if name in self.styles:
            raise ValueError(f"style {name!r} already exists")
        base = self.styles[base_name]
        self.styles[name] = Style({}, base)

    def set(self, name: str, prop: str, value) -> None:
        if prop not in DEFAULTS:
            raise KeyError(prop)
        self.styles[name].properties[prop] = value

    def clear(self, name: str, prop: str) -> None:
        if prop not in DEFAULTS:
            raise KeyError(prop)
        self.styles[name].properties.pop(prop, None)


def apply_commands(commands: list[list]) -> dict:
    """Run `commands` on a new style sheet and return what every style shows afterwards.

    commands: ["define", name, base_name], ["set", name, prop, value] or ["clear", name, prop],
    applied in order.
    Returns {style name: {property: value}} for every style, "Normal" included.
    """
    sheet = StyleSheet()
    for command in commands:
        action, *arguments = command
        if action == "define":
            sheet.define(*arguments)
        elif action == "set":
            sheet.set(*arguments)
        elif action == "clear":
            sheet.clear(*arguments)
        else:
            raise ValueError(f"unknown command {action!r}")
    return {name: style.shown() for name, style in sheet.styles.items()}

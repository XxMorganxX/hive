import re

NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _expand(template: str, start: int, variables: dict[str, str], inside_default: bool) -> tuple[str, int]:
    """Expand from start; inside a default, stop at its closing "}". Returns (text, index after it)."""
    output: list[str] = []
    index = start
    while index < len(template):
        char = template[index]
        if inside_default and char == "}":
            return "".join(output), index + 1
        if char != "$":
            output.append(char)
            index += 1
            continue
        following = template[index + 1 : index + 2]
        if following == "$":
            output.append("$")
            index += 2
        elif following == "{":
            name = NAME.match(template, index + 2)
            assert name is not None, "every ${ is followed by a name"
            value = variables.get(name.group())
            index = name.end()
            if template.startswith(":-", index):
                default, index = _expand(template, index + 2, variables, inside_default=True)
                output.append(value if value else default)
            else:
                index += 1  # the closing "}"
                output.append(value or "")
        elif (name := NAME.match(template, index + 1)) is not None:
            output.append(variables.get(name.group(), ""))
            index = name.end()
        else:
            output.append("$")
            index += 1
    return "".join(output), index


def expand_variables(template: str, variables: dict[str, str]) -> str:
    return _expand(template, 0, variables, inside_default=False)[0]

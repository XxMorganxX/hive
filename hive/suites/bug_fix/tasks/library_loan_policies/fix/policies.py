"""Loan rules for each kind of item the library lends."""

# The rules every item starts the day with. Any kind may set its own value for a rule.
OPENING_RULES = {"loan_days": 21, "renewals": 2, "daily_fine_cents": 20}


class Item:
    """Any item in the catalogue; every other kind is a subkind of it.

    Each kind keeps the rules set on it in a `rules` dict. A kind's value for a
    rule is the one set on the kind itself; for a rule it doesn't set itself, it
    follows its parent kinds as they stand at that moment, nearest first in
    Python's method resolution order (for an audiobook that is AudioBook, Media,
    Book, Item). So setting a rule on a kind changes that kind and every subkind
    that doesn't set the rule itself, never a parent or sibling kind, and a later
    change to a parent shows up in its subkinds too. Clearing a rule removes the
    kind's own setting, so the kind follows its parents again; clearing a rule a
    kind doesn't set itself changes nothing. A rule nobody sets has no value (None).
    """

    rules = dict(OPENING_RULES)

    @classmethod
    def set_rule(cls, name: str, value: int) -> None:
        # `cls.rules` on a kind without its own dict is a parent's dict: writing to it
        # would change the parent and every sibling. Give the kind a dict of its own,
        # holding only its own settings; inherited values are looked up, never copied,
        # so later changes to a parent still show through.
        if "rules" not in vars(cls):
            cls.rules = {}
        cls.rules[name] = value

    @classmethod
    def clear_rule(cls, name: str) -> None:
        vars(cls).get("rules", {}).pop(name, None)

    @classmethod
    def rule(cls, name: str) -> int | None:
        for kind in cls.__mro__:
            own = vars(kind).get("rules", {})
            if name in own:
                return own[name]
        return None


class Book(Item):
    pass


class ReferenceBook(Book):
    """Reference books normally stay in the building, but the desk can lend them."""


class Periodical(Item):
    pass


class Media(Item):
    pass


class DVD(Media):
    pass


class AudioBook(Media, Book):
    """A recorded book: media first, a book second."""


KINDS = {
    "item": Item,
    "book": Book,
    "reference": ReferenceBook,
    "periodical": Periodical,
    "media": Media,
    "dvd": DVD,
    "audiobook": AudioBook,
}


def reset_rules() -> None:
    """Back to the opening rules: OPENING_RULES set on Item, nothing set on any other kind."""
    for kind in KINDS.values():
        if kind is not Item and "rules" in vars(kind):
            delattr(kind, "rules")
    Item.rules = dict(OPENING_RULES)

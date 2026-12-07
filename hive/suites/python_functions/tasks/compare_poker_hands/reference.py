from collections import Counter

RANKS = "23456789TJQKA"
WHEEL = [12, 3, 2, 1, 0]  # A 5 4 3 2, as rank indexes from highest to lowest

STRAIGHT_FLUSH, FOUR, FULL_HOUSE, FLUSH, STRAIGHT, THREE, TWO_PAIR, PAIR, HIGH_CARD = range(9, 0, -1)


def _hand_key(hand: str) -> tuple[int, list[int]]:
    cards = hand.split(" ")
    counts = Counter(RANKS.index(card[0]) for card in cards)
    # Each rank once: more cards of that rank first, then the higher rank first.
    ranks = sorted(counts, key=lambda rank: (counts[rank], rank), reverse=True)
    shape = sorted(counts.values(), reverse=True)
    flush = len({card[1] for card in cards}) == 1
    straight_high = None
    if len(ranks) == 5:
        if ranks[0] - ranks[4] == 4:
            straight_high = ranks[0]
        elif ranks == WHEEL:
            straight_high = 3  # the five: the ace plays low
    if straight_high is not None:
        return (STRAIGHT_FLUSH if flush else STRAIGHT), [straight_high]
    if flush:
        return FLUSH, ranks
    category = {(4, 1): FOUR, (3, 2): FULL_HOUSE, (3, 1, 1): THREE, (2, 2, 1): TWO_PAIR,
                (2, 1, 1, 1): PAIR}.get(tuple(shape), HIGH_CARD)  # fmt: skip
    return category, ranks


def compare_poker_hands(a: str, b: str) -> int:
    key_a, key_b = _hand_key(a), _hand_key(b)
    return (key_a > key_b) - (key_a < key_b)

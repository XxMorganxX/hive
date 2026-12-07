"""Running maximum over the most recent readings of a stream."""

from collections import deque


class RollingMax:
    """Largest of the last `width` readings pushed so far.

    Readings are pushed with consecutive positions 0, 1, 2, ... After pushing the
    reading at position p, maximum() is the largest reading at positions
    p - width + 1 through p (or from 0, before `width` readings have arrived).
    """

    def __init__(self, width: int) -> None:
        if width < 1:
            raise ValueError("width must be at least 1")
        self.width = width
        # (position, reading) pairs with readings strictly decreasing from left to right:
        # a reading that is not larger than a newer one can never be the maximum again.
        self._candidates: deque[tuple[int, float]] = deque()

    def push(self, position: int, reading: float) -> None:
        while self._candidates and self._candidates[-1][1] <= reading:
            self._candidates.pop()
        self._candidates.append((position, reading))
        # Forget the candidates that have slid out of the window that ends at `position`.
        while self._candidates[0][0] <= position - self.width:
            self._candidates.popleft()

    def maximum(self) -> float:
        if not self._candidates:
            raise ValueError("no readings yet")
        return self._candidates[0][1]

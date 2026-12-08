"""The calls waiting for a lift car."""

UP = "up"
DOWN = "down"


def opposite(direction: str) -> str:
    return DOWN if direction == UP else UP


def is_ahead(target: int, floor: int, direction: str) -> bool:
    """Whether `target` lies beyond `floor` in `direction` (never true of `floor` itself)."""
    return target > floor if direction == UP else target < floor


class PendingCalls:
    """Car calls (floors pressed inside the car) and hall calls ((floor, direction) pressed on a
    landing) that have not been answered yet. Pressing the same button twice is one call."""

    def __init__(self, car_calls: list[int], hall_calls: list[list]) -> None:
        self.car = set(car_calls)
        self.hall = set()
        for floor, direction in hall_calls:
            if direction not in (UP, DOWN):
                raise ValueError(f"hall call direction must be {UP!r} or {DOWN!r}")
            self.hall.add((floor, direction))

    def __bool__(self) -> bool:
        return bool(self.car or self.hall)

    def waiting_at(self, floor: int) -> bool:
        """Whether any call, of any kind, is waiting at `floor`."""
        return floor in self.car or any(hall_floor == floor for hall_floor, _ in self.hall)

    def floors_ahead(self, floor: int, direction: str) -> list[int]:
        """Floors ahead of the car at which any call is waiting."""
        floors = self.car | {hall_floor for hall_floor, _ in self.hall}
        return sorted(target for target in floors if is_ahead(target, floor, direction))

    def stops_for(self, floor: int, direction: str) -> bool:
        """Whether a car travelling in `direction` stops at `floor` on its way: a car call, or a
        hall call for that direction, is waiting there."""
        return floor in self.car or (floor, direction) in self.hall

    def answer(self, floor: int, direction: str) -> None:
        """Answer the calls at `floor` that the car, travelling in `direction`, takes: the car
        call and the hall call for `direction`. A hall call the other way keeps waiting."""
        self.car.discard(floor)
        self.hall.discard((floor, direction))

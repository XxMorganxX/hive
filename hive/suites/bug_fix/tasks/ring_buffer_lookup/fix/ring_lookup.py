"""Find a message by sequence number in a snapshot of the telemetry ring buffer.

The buffer stores messages in slots 0..n-1 and overwrites the oldest one when it
is full, so a snapshot holds distinct sequence numbers in ascending order starting
at the slot of the oldest message and wrapping around to slot 0. For example
[7, 8, 9, 3, 4, 5, 6] has its oldest message, 3, in slot 3. A snapshot that never
wrapped is simply ascending.
"""


def _oldest_slot(snapshot: list[int]) -> int:
    """Slot of the smallest sequence number (the oldest message)."""
    low, high = 0, len(snapshot) - 1
    while low < high:
        middle = (low + high) // 2
        if snapshot[middle] > snapshot[high]:
            low = middle + 1
        else:
            high = middle
    return low


def _slot_of(snapshot: list[int], sequence: int) -> int:
    """Slot holding `sequence`, or -1. Binary search that keeps to the sorted half."""
    low, high = 0, len(snapshot) - 1
    while low <= high:
        middle = (low + high) // 2
        if snapshot[middle] == sequence:
            return middle
        if snapshot[low] <= snapshot[middle]:
            # snapshot[low..middle] is in ascending order.
            if snapshot[low] <= sequence < snapshot[middle]:
                high = middle - 1
            else:
                low = middle + 1
        else:
            # snapshot[middle..high] is in ascending order.
            if snapshot[middle] < sequence <= snapshot[high]:
                low = middle + 1
            else:
                high = middle - 1
    return -1


def locate(snapshot: list[int], sequence: int) -> dict:
    """Where message `sequence` is in a ring buffer snapshot.

    Returns {"slot": the slot holding it, "position": how many messages in the
    snapshot are older than it}, or {"slot": -1, "position": -1} when the snapshot
    does not hold it. An empty snapshot holds nothing.
    """
    slot = _slot_of(snapshot, sequence)
    if slot == -1:
        return {"slot": -1, "position": -1}
    position = (slot - _oldest_slot(snapshot)) % len(snapshot)
    return {"slot": slot, "position": position}

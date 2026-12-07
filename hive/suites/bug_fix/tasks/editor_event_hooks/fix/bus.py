"""The editor's event bus: plug-ins subscribe listeners to named events."""

from collections.abc import Callable


class Listener:
    """One subscription. Two subscriptions are the same only if they are the same object."""

    def __init__(self, listener_id: str, event: str, callback: Callable[[str], None], once: bool = False):
        self.id = listener_id
        self.event = event
        self.callback = callback
        self.once = once


class EventBus:
    """Listeners are called in the order they subscribed, following the dispatch rules
    of the DOM Standard's EventTarget:

    - an emit calls the listeners that were subscribed to that event when it started;
    - a listener subscribed while an emit is running is not called by that emit;
    - a listener unsubscribed while an emit is running is not called by that emit if
      it hasn't been called yet;
    - a `once` listener is unsubscribed just before it is called, so it is called once.
    """

    def __init__(self) -> None:
        self._listeners: dict[str, list[Listener]] = {}

    def subscribe(self, listener: Listener) -> bool:
        """Add a listener; an id already subscribed to any event is refused."""
        if self.find(listener.id) is not None:
            return False
        self._listeners.setdefault(listener.event, []).append(listener)
        return True

    def unsubscribe(self, listener_id: str) -> bool:
        listener = self.find(listener_id)
        if listener is None:
            return False
        self._listeners[listener.event].remove(listener)
        return True

    def find(self, listener_id: str) -> Listener | None:
        for listeners in self._listeners.values():
            for listener in listeners:
                if listener.id == listener_id:
                    return listener
        return None

    def subscriptions(self) -> dict[str, list[str]]:
        """{event: [listener ids in call order]} for every event that has listeners."""
        return {event: [listener.id for listener in listeners] for event, listeners in sorted(self._listeners.items()) if listeners}

    def emit(self, event: str) -> None:
        # Iterate over the listeners as they were when the emit started, and skip any
        # that were unsubscribed since, so changes made by listeners follow the rules above.
        for listener in list(self._listeners.get(event, [])):
            if not any(current is listener for current in self._listeners.get(event, [])):
                continue
            if listener.once:
                self.unsubscribe(listener.id)
            listener.callback(event)

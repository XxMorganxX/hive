"""Replaying a recorded plug-in session against the event bus, for the regression suite."""

from bus import EventBus, Listener


def replay(commands: list[list]) -> dict:
    """Run a recorded session and report which listeners were called.

    Commands, run in order:
        ["on", spec]      subscribe the listener described by `spec`
        ["off", id]       unsubscribe a listener
        ["emit", event]   emit an event
    A spec is {"id": str, "event": str, "once": bool (optional),
               "then": [command, ...] (optional)}. When the listener is called, it
    first records the call and then runs its "then" commands, which may be "on" or "off"
    commands (never "emit").

    Returns {"calls": ["<listener id>:<event>" for every call, in order],
             "subscribed": {event: [ids still subscribed, in call order]} for the
             events that still have listeners}.
    """
    bus = EventBus()
    calls: list[str] = []

    def run(command: list) -> None:
        kind, argument = command
        if kind == "on":
            bus.subscribe(make_listener(argument))
        elif kind == "off":
            bus.unsubscribe(argument)
        elif kind == "emit":
            bus.emit(argument)
        else:
            raise ValueError(f"unknown command {kind!r}")

    def make_listener(spec: dict) -> Listener:
        def callback(event: str) -> None:
            calls.append(f"{spec['id']}:{event}")
            for follow_up in spec.get("then", []):
                run(follow_up)

        return Listener(spec["id"], spec["event"], callback, once=spec.get("once", False))

    for command in commands:
        run(command)
    return {"calls": calls, "subscribed": bus.subscriptions()}

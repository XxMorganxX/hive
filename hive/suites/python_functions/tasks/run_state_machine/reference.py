def run_state_machine(transitions: dict[str, dict[str, str]], start: str, events: list[str]) -> list[str]:
    state = start
    visited = [state]
    for event in events:
        if state not in transitions:
            break
        state = transitions[state].get(event, state)
        visited.append(state)
    return visited

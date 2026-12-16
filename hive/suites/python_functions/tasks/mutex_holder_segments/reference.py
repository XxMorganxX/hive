def mutex_holder_segments(events: list[list]) -> list[list]:
    holder = None
    hold_count = 0
    waiting: list[str] = []
    holds: list[list] = []  # [name, start, end]; end stays None while the hold lasts
    for time, name, action in events:
        if action in ("acquire", "try"):
            if holder is None:
                holder, hold_count = name, 1
                holds.append([name, time, None])
            elif holder == name:
                hold_count += 1
            elif action == "acquire" and name not in waiting:
                waiting.append(name)
        elif action == "release":
            if holder == name:
                hold_count -= 1
                if hold_count == 0:
                    holds[-1][2] = time
                    if waiting:
                        holder, hold_count = waiting.pop(0), 1
                        holds.append([holder, time, None])
                    else:
                        holder = None
            elif name in waiting:
                waiting.remove(name)  # a waiting name that releases gives up its place
    segments: list[list] = []
    for name, start, end in holds:
        if end == start:
            continue  # zero-length holds are dropped before merging
        if segments and segments[-1][0] == name and segments[-1][2] == start:
            segments[-1][2] = end
        else:
            segments.append([name, start, end])
    return segments

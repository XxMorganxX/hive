"""The help desk's ticket router."""

from rotation import Rotation


def route_tickets(queues: dict[str, list[str]], events: list[list]) -> dict:
    """Assign one shift's tickets to agents.

    `queues` maps each queue name to the agents working it at the start of the shift, in
    line order (the first agent takes the queue's first ticket). An agent may work several
    queues; each queue has its own line (see rotation.Rotation). `events` happen in order
    and are one of:

        ["ticket", queue, ticket_id]   the queue's next agent in line takes the ticket
        ["join", agent, [queue, ...]]  the agent joins the line of each listed queue
        ["leave", agent]               the agent leaves the line of every queue

    A ticket for a queue with nobody in line, or for a queue not in `queues`, is assigned
    to None. Returns:
        {
            "assigned": [[ticket_id, agent or None], ...] in event order,
            "load": {agent: number of tickets taken, ...} in agent-name order, for
                    agents who took at least one ticket,
        }
    """
    lines = {name: Rotation(agents) for name, agents in queues.items()}
    assigned = []
    load: dict[str, int] = {}
    for event in events:
        kind = event[0]
        if kind == "ticket":
            _, queue, ticket_id = event
            line = lines.get(queue)
            agent = line.take() if line is not None else None
            assigned.append([ticket_id, agent])
            if agent is not None:
                load[agent] = load.get(agent, 0) + 1
        elif kind == "join":
            _, agent, names = event
            for name in names:
                if name in lines:
                    lines[name].join(agent)
        elif kind == "leave":
            for line in lines.values():
                line.leave(event[1])
    return {"assigned": assigned, "load": {agent: load[agent] for agent in sorted(load)}}

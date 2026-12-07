"""Handing out tickets to a team's agents in turn."""


class Rotation:
    """The agents of one queue, taking its tickets in turn.

    Think of the agents as standing in a line that loops round: the agent at the front
    takes the next ticket and then goes to the back. In memory the line is the list
    `agents` read as a circle, and `turn` is the index of the agent at the front, so the
    line reads agents[turn], agents[turn + 1], ..., wrapping round to agents[0].

    The line can change between tickets:

    - join(agent): the agent joins at the back of the line, so they take their first
      ticket after every agent already in the line has taken one more. Joining while
      already in the line changes nothing.
    - leave(agent): the agent leaves; everyone else keeps their place in the line, so
      the agent at the front stays at the front, unless the leaving agent was at the
      front, in which case the agent behind them moves up. Leaving a line you are not
      in changes nothing.
    """

    def __init__(self, agents: list[str]):
        self.agents = list(agents)
        self.turn = 0

    def join(self, agent: str) -> None:
        if agent in self.agents:
            return
        # The back of the line is the place just before the agent at the front.
        self.agents.insert(self.turn, agent)
        self.turn += 1

    def leave(self, agent: str) -> None:
        if agent not in self.agents:
            return
        position = self.agents.index(agent)
        del self.agents[position]
        if position < self.turn:
            self.turn -= 1

    def take(self) -> str | None:
        """The agent who takes the next ticket (None when the line is empty); that agent
        then goes to the back of the line."""
        if not self.agents:
            return None
        self.turn %= len(self.agents)
        agent = self.agents[self.turn]
        self.turn = (self.turn + 1) % len(self.agents)
        return agent

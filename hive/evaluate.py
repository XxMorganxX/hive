"""The trusted evaluator: one candidate on one suite split, k trials per task (P2, P8).

This is the only code that turns agent runs into numbers, so it is deliberately strict.
Every trial ends as exactly one of two outcomes:

- `scored`: the agent completed and the suite's grader returned a valid reward in [0, 1].
- `errored`: something prevented a measurement (the agent, its environment, the
  workspace or the grader). It carries an error class and is never graded.

Errored trials are left out of `measured_mean` (what we report) but count as 0 in
`selection_score` (what we promote on), so a candidate can't climb by pushing hard
tasks into errors. The report is written to disk as JSON, and loading it back
recomputes every aggregate instead of trusting the stored numbers.

Paths in the report are relative to the evaluation's out_dir ("trials/<task>/<n>"). The
report and its trials are copied into overseer briefs, and an absolute path would tell the
overseer where the live run directory, the HIVE repo and earlier runs' held-out results are.

Spend is reported trial by trial through `on_trial_cost`, not only in the finished
report: an evaluation aborted by Ctrl-C or a crash has still spent money, and the caller's
budget record must include it (P12).

Extensions are checked here, not trusted to the adapter (§5.2, P8). Every extension file
the adapter's ExtensionSpec matches in the candidate must appear loaded in a completed run's
LoadReport, or the trial is `harness_load_error` (an errored run is held to less; see
below); extension code that threw mid-run makes it `extension_error`. Both are errors, so
they score 0 in selection. Precedence:

- `model_mismatch` outranks everything: that run is not part of the experiment at all (P3).
- A report that shows an extension failed to load (marked not loaded, with a reason)
  replaces any other class: the candidate did not run as written. The agent's own account
  is kept after the load detail, since it may name the real cause.
- A missing report, a file missing from it, or a file marked not loaded without a reason
  only matters for a completed run. A run that errored (a timeout kill, a runner crash, a
  framework that never started) may never have reached its load phase, and calling that a
  load failure would point the overseer at the wrong cause. The rule is
  hive.extensions.load_problem's, so adapters that apply it agree with the controller.
- `extension_error` replaces `completed` and `agent_error` (the throw is the likely cause
  of the crash), but not `timeout`, `quota` or `provider_error`, which happen around the
  candidate's code rather than in it.

The load report is recorded in every trial's outcome, so the overseer's evidence shows
what actually loaded.

The model gateway (hive/gateway) is the authority for model use whenever a real provider is
under test. `evaluate(..., gateway=...)` opens a grant per trial, passes its endpoint to
`agent.run(..., endpoint=...)`, and always closes the grant, even when the run raises. The
ledger then decides (P3, P12), before the extension check above:

- Usage and cost are the ledger's. The adapter's own count stays only in its trace.
- Any gateway violation (a refused model, effort or cost parameter) or a call whose
  provider-reported model is not the experiment's makes the trial `model_mismatch`.
- A run that did not complete after hitting the call limit is `agent_error`, with the limit
  stated; a completed run is kept.
- An errored run with an upstream `insufficient_quota` or `rate_limit_exceeded` is `quota`.
- A call the provider reported no usage for, or one still running when the grant closed,
  keeps the result, but the detail says the trial's spend is a lower bound.

The ledger is written to the trial dir as gateway.json (calls, violations, limit_reached: no
token and no key), and a compact summary goes into the trial's outcome.

An execution backend (hive/sandbox; `evaluate(..., sandbox=...)`, None for the host) isolates
each trial. With one:

- the adapter must declare `supports_sandbox`, or the evaluation is refused before anything is
  built; `adapter.build(..., sandbox=backend)` lets it check its image, and a suite with
  `use_sandbox` (one that executes agent-written code) gets the backend for its verifier;
- each trial opens its own trial sandbox next to its gateway grant, passes it to
  `agent.run(..., sandbox=trial)` with the endpoint the container must use (the relay, same
  token), and always closes it: the sandbox first, so no container can still call the gateway,
  then the grant. A sandbox that can't be set up raises (SandboxError), like a failed build;
  an infrastructure failure is never scored as the candidate's (P8);
- closing returns the trial's egress record, straight to the controller. It is written to the
  trial dir as egress.json, summarized on the outcome (`egress`), and noted in the detail, but
  denied egress never changes the trial's status: some frameworks probe the network on start.

Without a backend nothing here changes: no sandbox is passed, and outcomes and reports carry no
egress fields.

What the week-8 arm comparison reads (§6.3, §7), recorded for every run:

- `controller_wall_clock_s`: the controller's own clock around the run (D16), the same for every
  arm and framework; the agent's self-reported `wall_clock_s` is kept beside it.
- `gateway.by_agent` and `gateway.unattributed_calls`: the ledger's calls, tokens, cost and call
  time grouped by the label each agent's calls carried. Attribution only; the trial's usage is
  the whole ledger's either way.
- Per task `sd` and `flips` across its k trials, and the report's `flip_rate` (the `hive noise`
  definition, errored as 0), so consistency is known for every run, not only noise runs; and
  `limit_reached_rate` for gateway runs (D8: every arm shares one call cap).
- A multi-agent run's framework-neutral `TeamRecord` becomes the outcome's `team` block, joined
  with the ledger per agent, and the report's `coordination` roll-up. Single-agent runs write
  neither key.
- A team run is recounted after it ends (tasks/pi-team-topologies.md D13): more distinct agent
  labels in the ledger than the team's `max_agents` plus main, or an agent trace no started agent
  accounts for, makes the trial `team_violation` (scored 0). Only model_mismatch outranks it.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import math
import re
import statistics
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from pathlib import Path, PurePath
from typing import TYPE_CHECKING, Any, Literal

from hive.contracts import (
    AGENT_ERROR_CLASSES,
    Agent,
    AgentAdapter,
    AgentResult,
    ExtensionLoad,
    Grade,
    LoadReport,
    ModelSpec,
    Split,
    Suite,
    Task,
    TeamAgent,
    TeamRecord,
    Usage,
)
from hive.agents.runner_protocol import model_matches
from hive.extensions import expected_extension_files, load_problem

if TYPE_CHECKING:
    from hive.candidate import Candidate
    from hive.gateway import ModelGateway, TrialLedger
    from hive.sandbox import DockerBackend

# team_violation is the controller's own verdict (D13): a team run that started more agents than its
# team allows, or left a trace no team agent accounts for. No adapter reports it.
TRIAL_ERROR_CLASSES = AGENT_ERROR_CLASSES + ("grader_error", "workspace_error", "team_violation")

TrialStatus = Literal["scored", "errored"]

REPORT_FILE = "report.json"
OUTCOME_FILE = "outcome.json"
GATEWAY_FILE = "gateway.json"
EGRESS_FILE = "egress.json"
TRIALS_DIR = "trials"

_SAFE_ID_CHARACTERS = re.compile(r"[^A-Za-z0-9._-]")
# Long enough to stay readable, short enough to keep the whole trial path well under OS limits.
_MAX_SAFE_ID_PREFIX = 80

# Upstream error codes that mean the provider account, not the candidate, stopped the run.
QUOTA_ERROR_CODES = ("insufficient_quota", "rate_limit_exceeded")
# Gateway calls whose spend the ledger could not count: the trial's cost is a lower bound.
UNBILLED_ERROR_CODES = ("usage_missing", "in_flight_at_close")


class EvaluationError(Exception):
    """The evaluation is misconfigured and no trial should be run."""


@dataclass(frozen=True)
class AgentCallSummary:
    """One agent's model use in one trial, from the gateway ledger (the calls carrying its label)."""

    calls: int = 0  # every ledger entry with its label, refusals included
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0
    duration_s: float = 0.0  # summed over its calls; a call still running at close adds nothing
    # Calls the model answered (status < 300): not cap or policy refusals, gateway or upstream
    # errors, or calls still running at close. The divisor of tokens per agent call.
    answered_calls: int = 0


@dataclass(frozen=True)
class GatewaySummary:
    """What the model gateway saw of one trial, in brief; the full ledger is in gateway.json."""

    calls: int
    models_reported: tuple[str, ...]  # distinct, sorted
    error_codes: tuple[str, ...]  # distinct, sorted: provider errors and gateway refusals
    violations: tuple[str, ...]
    limit_reached: bool
    spend_lower_bound: bool  # some call's usage is unknown, so the trial's cost undercounts
    # Model use per agent label (AGENT_LABEL_HEADER), sorted by label. Attribution only: the trial's
    # usage is the whole ledger's either way. A single-agent run has one label, or none.
    by_agent: Mapping[str, AgentCallSummary] = dataclasses.field(default_factory=dict)
    unattributed_calls: int = 0  # calls that carried no usable label

    @classmethod
    def of(cls, ledger: TrialLedger) -> GatewaySummary:
        return cls(
            calls=len(ledger.calls),
            models_reported=tuple(sorted({call.model_reported for call in ledger.calls if call.model_reported})),
            error_codes=tuple(sorted({call.error_code for call in ledger.calls if call.error_code})),
            violations=tuple(ledger.violations),
            limit_reached=ledger.limit_reached,
            spend_lower_bound=any(call.error_code in UNBILLED_ERROR_CODES for call in ledger.calls),
            by_agent=_calls_by_agent(ledger),
            unattributed_calls=sum(1 for call in ledger.calls if call.agent is None),
        )

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> GatewaySummary | None:
        if data is None:
            return None
        # Summaries written before per-agent attribution have neither key.
        # Summaries written before answered_calls counted every call as answered.
        by_agent = {label: AgentCallSummary(**{"answered_calls": calls["calls"], **calls})
                    for label, calls in data.get("by_agent", {}).items()}  # fmt: skip
        return cls(calls=data["calls"], models_reported=tuple(data["models_reported"]),
                   error_codes=tuple(data["error_codes"]), violations=tuple(data["violations"]),
                   limit_reached=data["limit_reached"], spend_lower_bound=data["spend_lower_bound"],
                   by_agent=by_agent, unattributed_calls=data.get("unattributed_calls", 0))  # fmt: skip


def _calls_by_agent(ledger: TrialLedger) -> dict[str, AgentCallSummary]:
    totals: dict[str, AgentCallSummary] = {}
    for call in ledger.calls:
        if call.agent is None:
            continue
        seen = totals.get(call.agent, AgentCallSummary())
        totals[call.agent] = AgentCallSummary(
            calls=seen.calls + 1,
            input_tokens=seen.input_tokens + call.usage.input_tokens,
            output_tokens=seen.output_tokens + call.usage.output_tokens,
            cache_read_tokens=seen.cache_read_tokens + call.usage.cache_read_tokens,
            cache_write_tokens=seen.cache_write_tokens + call.usage.cache_write_tokens,
            cost_usd=seen.cost_usd + call.usage.cost_usd,
            duration_s=seen.duration_s + (call.duration_s or 0.0),
            answered_calls=seen.answered_calls + (1 if 0 < call.status < 300 else 0),
        )
    return dict(sorted(totals.items()))


@dataclass(frozen=True)
class EgressSummary:
    """What the egress sidecar denied during one trial, in brief; the full list is in egress.json."""

    denied: int  # every denied attempt
    targets: tuple[str, ...]  # distinct, sorted (of the attempts the sidecar kept)

    @classmethod
    def of(cls, record: Any) -> EgressSummary:
        return cls(denied=int(record.total), targets=tuple(record.targets))

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> EgressSummary | None:
        if data is None:
            return None
        return cls(denied=data["denied"], targets=tuple(data["targets"]))


@dataclass(frozen=True)
class TrialOutcome:
    task_id: str
    trial: int  # 1-based
    status: TrialStatus
    reward: float | None  # set only when scored
    error_class: str | None  # one of TRIAL_ERROR_CLASSES, set only when errored
    detail: str
    usage: Usage
    wall_clock_s: float
    trial_dir: str  # relative to the evaluation's out_dir ("trials/<task>/<n>"); holds workdir/, trace/, outcome.json
    # What the run reported loading, so the evidence shows which extensions ran. None when the
    # run returned none (no extensions, or no usable result at all).
    load_report: LoadReport | None = None
    # The model gateway's account of the trial; None when no gateway was used (scripted runs).
    gateway: GatewaySummary | None = None
    # Denied egress from the trial's sandbox; None on the host backend, where nothing is watched.
    egress: EgressSummary | None = None
    # The run's duration as the controller measured it, from opening the trial's grant and sandbox
    # to closing them, grading excluded (D16). The same clock for every arm and framework, unlike
    # the agent's own `wall_clock_s`. None when the run never started (workspace_error) or for
    # outcomes written before it existed.
    controller_wall_clock_s: float | None = None
    # What a multi-agent run reported of its team; None for single-agent runs.
    team: TeamRecord | None = None

    def to_dict(self) -> dict[str, Any]:
        data = {**asdict(self), "usage": asdict(self.usage)}
        if self.egress is None:
            del data["egress"]  # host runs write exactly what they wrote before sandboxes existed
        if self.team is None:
            del data["team"]  # single-agent runs write no team block
        else:
            data["team"] = _team_block(self.team, self.gateway, self.controller_wall_clock_s)
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> TrialOutcome:
        # Outcomes written before load reports or the gateway existed have no key; they recorded none.
        report = data.get("load_report")
        return cls(**{**data, "usage": Usage(**data["usage"]), "load_report": _load_report_from_dict(report),
                      "gateway": GatewaySummary.from_dict(data.get("gateway")),
                      "egress": EgressSummary.from_dict(data.get("egress")),
                      "team": _team_from_block(data.get("team"))})  # fmt: skip


COORDINATION_SHARE_BASIS = (
    "estimate: tokens classified from the agents' own sessions (coordination = turns that only used team "
    "tools), not from the gateway ledger"
)
UNREGISTERED_ROLE = "unregistered"  # a label in the ledger that no agent of the team record carries


def _team_block(team: TeamRecord, gateway: GatewaySummary | None, wall_s: float | None) -> dict[str, Any]:
    """The team block written to outcome.json: the record as reported, plus derived numbers for
    readers (from_dict ignores those). Per-agent model use is the gateway ledger's, joined on the
    label; None throughout when the trial had no gateway."""
    agents = []
    for agent in team.agents:
        calls = None if gateway is None else gateway.by_agent.get(agent.agent_id, AgentCallSummary())
        agents.append({**asdict(agent),
                       "calls": None if calls is None else calls.calls,
                       "answered_calls": None if calls is None else calls.answered_calls,
                       "input_tokens": None if calls is None else calls.input_tokens,
                       "output_tokens": None if calls is None else calls.output_tokens,
                       "cost_usd": None if calls is None else calls.cost_usd})  # fmt: skip
    return {
        "shape": team.shape,
        "agents_spawned": _agents_spawned(team),
        "max_depth": _max_depth(team),
        "agents": agents,
        "coordination_tokens": team.coordination_tokens,
        "work_tokens": team.work_tokens,
        "answer_tokens": team.answer_tokens,
        "coordination_token_share": _coordination_share([team]),
        "coordination_token_share_basis": COORDINATION_SHARE_BASIS,
        "messages": team.messages,
        "refusals": list(team.refusals),
        "unattributed_calls": None if gateway is None else gateway.unattributed_calls,
        "parallelism": _parallelism(team, wall_s),
        "max_agents": team.max_agents,
        "missing": list(team.missing),
        "unregistered": list(team.unregistered),
        "tampered": list(team.tampered),
    }


def _team_from_block(data: Mapping[str, Any] | None) -> TeamRecord | None:
    if data is None:
        return None
    fields = [field.name for field in dataclasses.fields(TeamAgent)]
    return TeamRecord(
        shape=data["shape"],
        # Agents written before blocked_s have none: it stays None.
        agents=tuple(TeamAgent(**{name: agent[name] for name in fields if name in agent}) for agent in data["agents"]),
        coordination_tokens=data["coordination_tokens"],
        work_tokens=data["work_tokens"],
        answer_tokens=data["answer_tokens"],
        messages=data["messages"],
        refusals=tuple(data["refusals"]),
        # Blocks written before the D13 check have none of these.
        max_agents=data.get("max_agents"),
        missing=tuple(data.get("missing", ())),
        unregistered=tuple(data.get("unregistered", ())),
        tampered=tuple(data.get("tampered", ())),
    )


def _agents_spawned(team: TeamRecord) -> int:
    """Helpers started: every agent but the entry one."""
    return sum(1 for agent in team.agents if agent.parent is not None)


def _max_depth(team: TeamRecord) -> int:
    return max((agent.depth for agent in team.agents), default=0)


def _coordination_share(teams: Sequence[TeamRecord]) -> float | None:
    coordination = sum(team.coordination_tokens for team in teams)
    classified = sum(team.coordination_tokens + team.work_tokens + team.answer_tokens for team in teams)
    return coordination / classified if classified else None


def _parallelism(team: TeamRecord, wall_s: float | None) -> float | None:
    """Agents working at once, on average: each agent's running time less the time it sat waiting
    on its own delegated helpers (blocked_s), summed, over the trial's wall clock. About 1 when one
    agent works at a time (a chain of delegates included), 3 when three work at once. Main's time
    includes its start-up, as the trial's does. An agent with no blocked_s counts all its time."""
    if not wall_s or not team.agents or any(agent.wall_clock_s is None for agent in team.agents):
        return None
    working = sum(max(0.0, agent.wall_clock_s - (agent.blocked_s or 0.0)) for agent in team.agents)
    return working / wall_s


def _load_report_from_dict(data: Mapping[str, Any] | None) -> LoadReport | None:
    if data is None:
        return None
    return LoadReport(
        extensions=tuple(
            ExtensionLoad(path=load["path"], loaded=load["loaded"], error=load["error"],
                          registered=tuple(load["registered"]))  # fmt: skip
            for load in data["extensions"]
        ),
        runtime_errors=tuple(data["runtime_errors"]),
    )


@dataclass(frozen=True)
class TaskOutcome:
    task_id: str
    trials: tuple[TrialOutcome, ...]

    @property
    def n_scored(self) -> int:
        return sum(1 for trial in self.trials if trial.status == "scored")

    @property
    def n_errored(self) -> int:
        return sum(1 for trial in self.trials if trial.status == "errored")

    @property
    def measured_mean(self) -> float | None:
        """Mean reward over scored trials only; None when nothing was measured."""
        rewards = [trial.reward for trial in self.trials if trial.status == "scored"]
        return sum(rewards) / len(rewards) if rewards else None

    @property
    def selection_reward(self) -> float:
        """Mean reward over every trial, errored ones counted as 0 (P8)."""
        if not self.trials:
            return 0.0
        total = sum(trial.reward for trial in self.trials if trial.status == "scored")
        return total / len(self.trials)

    def _selection_rewards(self) -> list[float]:
        return [trial.reward if trial.status == "scored" else 0.0 for trial in self.trials]

    @property
    def sd(self) -> float | None:
        """Sample standard deviation of the trial rewards (errored as 0, P8); None below two trials."""
        rewards = self._selection_rewards()
        return statistics.stdev(rewards) if len(rewards) >= 2 else None

    @property
    def flips(self) -> bool:
        """Whether the task's trials disagree, as `hive noise` defines a flip (errored counts as 0)."""
        return len(set(self._selection_rewards())) > 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "n_scored": self.n_scored,
            "n_errored": self.n_errored,
            "measured_mean": self.measured_mean,
            "selection_reward": self.selection_reward,
            "sd": self.sd,
            "flips": self.flips,
            "trials": [trial.to_dict() for trial in self.trials],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> TaskOutcome:
        return cls(task_id=data["task_id"], trials=tuple(TrialOutcome.from_dict(t) for t in data["trials"]))


@dataclass(frozen=True)
class EvalReport:
    """One candidate on one split. Aggregates are always computed from the trials."""

    candidate_id: str
    suite: str
    split: Split
    model: str  # ModelSpec.qualified
    trials_per_task: int
    tasks: tuple[TaskOutcome, ...]

    @property
    def selection_score(self) -> float:
        """Mean of per-task selection rewards. This is the number promotion uses."""
        if not self.tasks:
            return 0.0
        return sum(task.selection_reward for task in self.tasks) / len(self.tasks)

    @property
    def measured_mean(self) -> float | None:
        """Mean of per-task measured means over tasks with at least one scored trial."""
        means = [task.measured_mean for task in self.tasks if task.measured_mean is not None]
        return sum(means) / len(means) if means else None

    @property
    def stderr(self) -> float:
        """Standard error of selection_score, treating tasks as the sampled unit."""
        if len(self.tasks) < 2:
            return 0.0
        rewards = [task.selection_reward for task in self.tasks]
        return statistics.stdev(rewards) / math.sqrt(len(rewards))

    @property
    def n_trials(self) -> int:
        return sum(len(task.trials) for task in self.tasks)

    @property
    def n_errored(self) -> int:
        return sum(task.n_errored for task in self.tasks)

    @property
    def usage(self) -> Usage:
        total = Usage()
        for task in self.tasks:
            for trial in task.trials:
                total = total + trial.usage
        return total

    @property
    def cost_usd(self) -> float:
        return self.usage.cost_usd

    def _trials(self) -> list[TrialOutcome]:
        return [trial for task in self.tasks for trial in task.trials]

    @property
    def n_trials_with_denied_egress(self) -> int:
        return sum(1 for trial in self._trials() if trial.egress is not None and trial.egress.denied)

    @property
    def egress_denied_attempts(self) -> int:
        return sum(trial.egress.denied for trial in self._trials() if trial.egress is not None)

    @property
    def n_flipping_tasks(self) -> int:
        return sum(1 for task in self.tasks if task.flips)

    @property
    def flip_rate(self) -> float:
        """Share of tasks whose trials disagree: consistency across k for every run, not only noise runs."""
        return self.n_flipping_tasks / len(self.tasks) if self.tasks else 0.0

    @property
    def limit_reached_rate(self) -> float | None:
        """Share of gateway trials that hit the model call cap (D8: one cap for every arm); None without one."""
        gated = [trial for trial in self._trials() if trial.gateway is not None]
        return sum(1 for trial in gated if trial.gateway.limit_reached) / len(gated) if gated else None

    @property
    def coordination(self) -> dict[str, Any] | None:
        """The §7 coordination roll-up over the trials that reported a team; None when none did."""
        teamed = [trial for trial in self._trials() if trial.team is not None]
        if not teamed:
            return None
        by_role: dict[str, dict[str, Any]] = {}
        for trial in teamed:
            if trial.gateway is None:
                continue
            roles = {agent.agent_id: agent.role for agent in trial.team.agents}
            for label, calls in trial.gateway.by_agent.items():
                role = by_role.setdefault(roles.get(label, UNREGISTERED_ROLE), {
                    "calls": 0, "answered_calls": 0, "input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0,
                    "cache_write_tokens": 0, "cost_usd": 0.0})  # fmt: skip
                for key in role:
                    role[key] += getattr(calls, key)
        calls = sum(role["answered_calls"] for role in by_role.values())  # refusals and errors are not agent calls
        tokens = sum(role["input_tokens"] + role["output_tokens"] + role["cache_read_tokens"]
                     + role["cache_write_tokens"] for role in by_role.values())  # fmt: skip
        parallelism = [value for trial in teamed
                       if (value := _parallelism(trial.team, trial.controller_wall_clock_s)) is not None]  # fmt: skip
        return {
            "n_team_trials": len(teamed),
            "mean_agents_spawned": statistics.fmean(_agents_spawned(trial.team) for trial in teamed),
            "mean_max_depth": statistics.fmean(_max_depth(trial.team) for trial in teamed),
            "tokens_per_agent_call": tokens / calls if calls else None,
            "coordination_token_share": _coordination_share([trial.team for trial in teamed]),
            "coordination_token_share_basis": COORDINATION_SHARE_BASIS,
            "cost_by_role": dict(sorted(by_role.items())),
            "unattributed_calls": sum(trial.gateway.unattributed_calls for trial in teamed if trial.gateway),
            "mean_parallelism": statistics.fmean(parallelism) if parallelism else None,
        }

    def to_dict(self) -> dict[str, Any]:
        data = self._to_dict()
        if any(trial.egress is not None for trial in self._trials()):  # sandboxed runs only
            data["n_trials_with_denied_egress"] = self.n_trials_with_denied_egress
            data["egress_denied_attempts"] = self.egress_denied_attempts
        if self.limit_reached_rate is not None:  # gateway runs only
            data["limit_reached_rate"] = self.limit_reached_rate
        if self.coordination is not None:  # team runs only
            data["coordination"] = self.coordination
        return data

    def _to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "suite": self.suite,
            "split": self.split,
            "model": self.model,
            "trials_per_task": self.trials_per_task,
            # Aggregates are written for human readers and the overseer; from_dict ignores them.
            "selection_score": self.selection_score,
            "measured_mean": self.measured_mean,
            "stderr": self.stderr,
            "n_trials": self.n_trials,
            "n_errored": self.n_errored,
            "usage": asdict(self.usage),
            "cost_usd": self.cost_usd,
            "n_flipping_tasks": self.n_flipping_tasks,
            "flip_rate": self.flip_rate,
            "tasks": [task.to_dict() for task in self.tasks],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> EvalReport:
        return cls(
            candidate_id=data["candidate_id"],
            suite=data["suite"],
            split=data["split"],
            model=data["model"],
            trials_per_task=data["trials_per_task"],
            tasks=tuple(TaskOutcome.from_dict(task) for task in data["tasks"]),
        )


def safe_task_dirname(task_id: str) -> str:
    """A directory name for a task id: deterministic, and distinct for distinct ids.

    Ids that are already safe are kept as-is so trial paths stay readable. Anything
    altered (unsafe characters, '.'/'..', empty, or too long) gets a hash of the
    original id appended, so two ids that sanitize alike still land apart.
    """
    kept = _SAFE_ID_CHARACTERS.sub("_", task_id)
    altered = kept != task_id or kept in {"", ".", ".."} or len(kept) > _MAX_SAFE_ID_PREFIX
    if not altered:
        return task_id
    digest = hashlib.sha256(task_id.encode()).hexdigest()[:10]
    return f"{kept[:_MAX_SAFE_ID_PREFIX]}-{digest}"


def evaluate(
    candidate: Candidate,
    adapter: AgentAdapter,
    suite: Suite,
    split: Split,
    *,
    model: ModelSpec,
    agent_settings: Mapping[str, Any],
    trials_per_task: int,
    out_dir: Path,
    concurrency: int = 1,
    on_trial_cost: Callable[[float], None] | None = None,
    gateway: ModelGateway | None = None,
    sandbox: DockerBackend | None = None,
) -> EvalReport:
    """Run every task in `split` `trials_per_task` times and write report.json under `out_dir`.

    `on_trial_cost` is called in the calling thread with each trial's validated cost as the
    trial finishes, so a caller can keep an exact spend record even if this raises.

    `gateway`, a running ModelGateway, is required for every real provider: each trial gets
    its own grant, and the trial's ledger decides its usage and model checks (see the module
    docstring). Without one, `agent.run` is called without an endpoint.

    `sandbox`, a running execution backend (hive.sandbox.open_backend), runs every trial in its
    own container (see the module docstring). None, the host backend, changes nothing.

    Raises EvaluationError for configuration bugs, before any agent is built or run.
    Exceptions from `adapter.build` propagate: a candidate that can't be built is an
    environment or config problem, not a trial outcome. If anything interrupts the
    collection (Ctrl-C, or a trial that raised), queued trials are cancelled, running ones
    finish and are still reported through `on_trial_cost`, and the exception propagates.
    """
    if trials_per_task < 1:
        raise EvaluationError(f"trials_per_task must be at least 1, got {trials_per_task}")
    if concurrency < 1:
        raise EvaluationError(f"concurrency must be at least 1, got {concurrency}")
    if candidate.agent != adapter.name:
        raise EvaluationError(
            f"candidate {candidate.id} belongs to agent adapter {candidate.agent!r}, not {adapter.name!r}"
        )
    if sandbox is not None and not getattr(adapter, "supports_sandbox", False):
        raise EvaluationError(f"agent adapter {adapter.name!r} cannot run its trials in a container; "
                              'use [execution] backend = "host" for it')  # fmt: skip
    tasks = suite.tasks(split)
    _check_tasks(tasks, suite.name, split)

    out_dir = Path(out_dir).resolve()
    trials_root = out_dir / TRIALS_DIR
    if trials_root.exists():
        # Leftover workdirs from an earlier run would leak files into this one.
        raise EvaluationError(f"{trials_root} already exists; evaluate into a fresh directory")
    trials_root.mkdir(parents=True)

    # Once per evaluation: the candidate is fixed for its whole evaluation, and the controller,
    # not the adapter, decides which of its files must load (P8).
    expected_extensions = tuple(expected_extension_files(candidate, adapter.extension_spec()))

    if sandbox is None:
        agent = adapter.build(candidate, model, agent_settings)
    else:
        use_sandbox = getattr(suite, "use_sandbox", None)
        if callable(use_sandbox):  # a suite that runs agent-written code grades in its own container
            use_sandbox(sandbox)
        agent = adapter.build(candidate, model, agent_settings, sandbox=sandbox)

    jobs = [(task, trial) for task in tasks for trial in range(1, trials_per_task + 1)]
    trial_context = _TrialContext(agent, suite, model, expected_extensions, gateway, sandbox=sandbox)
    outcomes = _run_all(jobs, trial_context, trials_root, concurrency, on_trial_cost or _ignore_cost)

    report = EvalReport(
        candidate_id=candidate.id,
        suite=suite.name,
        split=split,
        model=model.qualified,
        trials_per_task=trials_per_task,
        tasks=tuple(
            TaskOutcome(
                task_id=task.id,
                trials=tuple(outcomes[(task.id, trial)] for trial in range(1, trials_per_task + 1)),
            )
            for task in tasks
        ),
    )
    _write_json(out_dir / REPORT_FILE, report.to_dict())
    return report


def _ignore_cost(cost: float) -> None:
    pass


@dataclass
class _TrialContext:
    """What every trial of one evaluation shares."""

    agent: Agent
    suite: Suite
    model: ModelSpec
    expected_extensions: Sequence[str]
    gateway: ModelGateway | None
    # Gateway spend of trials that raised out of the run (Ctrl-C): they have no outcome, but
    # the money is spent. Appended from worker threads; list.append is atomic.
    interrupted_costs: list[float] = dataclasses.field(default_factory=list)
    sandbox: DockerBackend | None = None  # the execution backend; None runs trials on the host


def _run_all(
    jobs: Sequence[tuple[Task, int]],
    context: _TrialContext,
    trials_root: Path,
    concurrency: int,
    on_trial_cost: Callable[[float], None],
) -> dict[tuple[str, int], TrialOutcome]:
    """Run every job on a pool and return its outcomes keyed by (task id, trial).

    Outcomes are keyed, and the report built in job order, so completion order never
    changes the report. Costs are reported in completion order, as the money is spent.
    """
    pool = ThreadPoolExecutor(max_workers=concurrency)
    futures: dict[Future[TrialOutcome], tuple[str, int]] = {}
    reported: set[Future[TrialOutcome]] = set()
    outcomes: dict[tuple[str, int], TrialOutcome] = {}

    def report(future: Future[TrialOutcome]) -> None:
        # Marked first, so a cost is never reported twice even if the callback is interrupted.
        reported.add(future)
        outcome = future.result()
        outcomes[futures[future]] = outcome
        on_trial_cost(outcome.usage.cost_usd)

    try:
        for task, trial in jobs:
            future = pool.submit(_run_trial, context, task, trial, trials_root)
            futures[future] = (task.id, trial)
        for future in as_completed(futures):
            report(future)
    except BaseException:
        # A plain `with` would wait for every queued trial, each a paid agent run, before
        # letting the exception out. Cancel the queue, let running trials finish, and
        # still report what they cost before re-raising.
        pool.shutdown(wait=True, cancel_futures=True)
        for future in futures:
            if future in reported or future.cancelled() or future.exception() is not None:
                continue
            reported.add(future)
            on_trial_cost(future.result().usage.cost_usd)
        for cost in context.interrupted_costs:
            on_trial_cost(cost)
        raise
    pool.shutdown(wait=True)
    return outcomes


def _check_tasks(tasks: Sequence[Task], suite_name: str, split: Split) -> None:
    if not tasks:
        raise EvaluationError(f"suite {suite_name!r} has no tasks in split {split!r}")
    seen_ids: set[str] = set()
    seen_dirnames: dict[str, str] = {}
    for task in tasks:
        if task.split != split:
            # A task from another split here would breach the split walls (P7).
            raise EvaluationError(f"suite {suite_name!r} returned task {task.id!r} from split {task.split!r} for {split!r}")
        if task.id in seen_ids:
            raise EvaluationError(f"suite {suite_name!r} has duplicate task id {task.id!r} in split {split!r}")
        seen_ids.add(task.id)
        # Case-insensitive filesystems (the macOS default) would merge these trial directories.
        folded = safe_task_dirname(task.id).casefold()
        if folded in seen_dirnames:
            raise EvaluationError(
                f"task ids {seen_dirnames[folded]!r} and {task.id!r} differ only by case and would share a directory"
            )
        seen_dirnames[folded] = task.id


def _run_trial(context: _TrialContext, task: Task, trial: int, trials_root: Path) -> TrialOutcome:
    relative_trial_dir = f"{TRIALS_DIR}/{safe_task_dirname(task.id)}/{trial}"
    trial_dir = trials_root.parent / relative_trial_dir
    workdir = trial_dir / "workdir"
    trace_dir = trial_dir / "trace"
    workdir.mkdir(parents=True)
    trace_dir.mkdir()

    def outcome(
        status: TrialStatus, reward, error_class, detail, usage=Usage(), wall_clock_s=0.0, load_report=None,
        gateway=None, egress=None, controller_wall_clock_s=None, team=None,
    ) -> TrialOutcome:
        return TrialOutcome(
            task_id=task.id,
            trial=trial,
            status=status,
            reward=reward,
            error_class=error_class,
            detail=detail,
            usage=usage,
            wall_clock_s=wall_clock_s,
            trial_dir=relative_trial_dir,
            load_report=load_report,
            gateway=gateway,
            egress=egress,
            controller_wall_clock_s=controller_wall_clock_s,
            team=team,
        )

    workspace_problem = _materialize_workspace(task.workspace_files, workdir)
    if workspace_problem is not None:
        result = outcome("errored", None, "workspace_error", workspace_problem)
    else:
        result = _run_and_grade(context, task, trial_dir, workdir, trace_dir, outcome)
    _write_json(trial_dir / OUTCOME_FILE, result.to_dict())
    return result


@dataclass(frozen=True)
class _Account:
    """A run's account before grading. error_class None means it completed and will be graded."""

    error_class: str | None
    detail: str
    usage: Usage
    wall_clock_s: float
    load_report: LoadReport | None = None
    result: AgentResult | None = None  # set only when the result was well formed
    check_loads: bool = False  # whether the controller's extension check applies
    team: TeamRecord | None = None


def _run_and_grade(context: _TrialContext, task: Task, trial_dir: Path, workdir: Path, trace_dir: Path,
                   outcome) -> TrialOutcome:  # fmt: skip
    started = time.monotonic()
    ledger = None
    egress = None
    if context.sandbox is not None:
        returned, ledger, egress = _run_sandboxed(context, task, trial_dir, workdir, trace_dir)
    elif context.gateway is None:
        returned = _call(lambda: context.agent.run(task, workdir, trace_dir))
    else:
        trial_key, endpoint = context.gateway.open_trial()
        run_returned = False
        try:
            returned = _call(lambda: context.agent.run(task, workdir, trace_dir, endpoint=endpoint))
            run_returned = True
        finally:
            # Always, even on Ctrl-C: the token must stop working and the spend must be counted.
            ledger = context.gateway.close_trial(trial_key)
            _write_json(trial_dir / GATEWAY_FILE, _ledger_to_dict(ledger))
            if not run_returned:
                context.interrupted_costs.append(ledger.usage.cost_usd)

    # Measured here, after the grant and sandbox are closed and before grading (D16).
    controller_wall_clock_s = time.monotonic() - started
    account = _account_for(returned, controller_wall_clock_s)
    note = ""
    if ledger is not None:
        account = _apply_ledger(account, ledger, context.model, context.gateway.max_calls_per_trial)
        if any(call.error_code in UNBILLED_ERROR_CODES for call in ledger.calls):
            note = _lower_bound_note(ledger)
    if account.check_loads:
        error_class, detail = _apply_load_check(account.error_class, account.detail, context.expected_extensions,
                                                account.load_report)  # fmt: skip
        account = dataclasses.replace(account, error_class=error_class, detail=detail)
    account = _apply_team_check(account, ledger)
    summary = GatewaySummary.of(ledger) if ledger is not None else None
    egress_summary = EgressSummary.of(egress) if egress is not None else None
    if egress_summary is not None and egress_summary.denied:
        egress_note = _egress_note(egress_summary)
        note = f"{note}; {egress_note}" if note else egress_note

    def finish(status: TrialStatus, reward, error_class, detail) -> TrialOutcome:
        detail = f"{detail}; {note}" if detail and note else (detail or note)
        return outcome(status, reward, error_class, detail, account.usage, account.wall_clock_s,
                       account.load_report, summary, egress_summary, controller_wall_clock_s, account.team)  # fmt: skip

    if account.error_class is not None:
        return finish("errored", None, account.error_class, account.detail)
    result = account.result
    try:
        grade = context.suite.grade(task, result, workdir)
    except Exception as error:
        return finish("errored", None, "grader_error", _describe(error))
    problem = _grade_problem(grade)
    if problem is not None:
        return finish("errored", None, "grader_error", problem)
    return finish("scored", float(grade.reward), None, grade.detail)


def _run_sandboxed(context: _TrialContext, task: Task, trial_dir: Path, workdir: Path,
                   trace_dir: Path) -> tuple[object, TrialLedger | None, Any]:  # fmt: skip
    """Run one trial in its own sandbox: (what run returned, the gateway ledger, the egress record).

    The sandbox is opened after the grant and closed before it, so no container is left that
    could still spend on the trial's token. Both are always closed, even on Ctrl-C."""
    grant = context.gateway.open_trial() if context.gateway is not None else None
    trial_sandbox = None
    egress = None
    ledger = None
    run_returned = False
    try:
        trial_sandbox = context.sandbox.open_trial(grant[1] if grant is not None else None)
        kwargs: dict[str, Any] = {"sandbox": trial_sandbox}
        if trial_sandbox.endpoint is not None:
            kwargs["endpoint"] = trial_sandbox.endpoint
        returned = _call(lambda: context.agent.run(task, workdir, trace_dir, **kwargs))
        run_returned = True
    finally:
        if trial_sandbox is not None:
            egress = trial_sandbox.close()
            _write_json(trial_dir / EGRESS_FILE, egress.to_dict())
        if grant is not None:
            ledger = context.gateway.close_trial(grant[0])
            _write_json(trial_dir / GATEWAY_FILE, _ledger_to_dict(ledger))
            if not run_returned:
                context.interrupted_costs.append(ledger.usage.cost_usd)
    return returned, ledger, egress


def _egress_note(egress: EgressSummary) -> str:
    shown = ", ".join(egress.targets[:5]) + (", ..." if len(egress.targets) > 5 else "")
    return f"egress denied: {egress.denied} attempt(s) to reach {shown or 'unrecorded targets'} (blocked; only the model gateway is reachable)"


def _call(run: Callable[[], object]) -> object:
    """What run returned, or the Exception it raised (the contract says run never raises, but an
    adapter bug is still a trial outcome). A BaseException such as Ctrl-C propagates."""
    try:
        return run()
    except Exception as error:
        return error


def _account_for(returned: object, elapsed_s: float) -> _Account:
    """The agent's own account of the run, checked field by field."""
    if isinstance(returned, Exception):
        return _Account("agent_error", _describe(returned), Usage(), elapsed_s)
    if not isinstance(returned, AgentResult):
        return _Account("agent_error", f"agent returned {type(returned).__name__}, not AgentResult", Usage(), elapsed_s)
    result = returned
    usage, usage_problem = _checked_usage(result.usage)
    load_report, report_problem = _checked_load_report(result.load_report)
    team, team_problem = _checked_team(getattr(result, "team", None))
    field_problems = [problem for problem in (_result_field_problem(result), report_problem, team_problem) if problem]
    field_problem = "; ".join(field_problems) or None
    if field_problem is not None:
        # Every field ends up in outcome.json and in the overseer's evidence, so a value that
        # can't be serialized or compared would abort the whole evaluation, not just this trial.
        detail = field_problem if usage_problem is None else f"{field_problem}; {usage_problem}"
        return _Account("agent_error", f"agent returned a malformed result: {detail}", usage, elapsed_s)
    if usage_problem is not None:
        # Spend feeds the budget cap (P12): a negative cost would offset real spend and a NaN
        # would make every cap comparison False, so an unusable report can't be trusted at all.
        return _Account("agent_error", f"agent reported invalid usage: {usage_problem}", usage, result.wall_clock_s,
                        load_report, team=team)  # fmt: skip
    if result.status not in ("completed", "errored"):
        return _Account("agent_error", f"unknown agent status {result.status!r}", usage, result.wall_clock_s,
                        load_report, team=team)  # fmt: skip
    if result.status == "errored":
        error_class, detail = _agent_error(result)
    else:
        error_class, detail = None, ""
    return _Account(error_class, detail, usage, result.wall_clock_s, load_report, result, check_loads=True,
                    team=team)  # fmt: skip


def _apply_ledger(account: _Account, ledger: TrialLedger, model: ModelSpec, max_calls: int) -> _Account:
    """The account after the gateway's ledger, which outranks the agent on usage and model use."""
    account = dataclasses.replace(account, usage=ledger.usage)

    def errored(error_class: str, detail: str) -> _Account:
        if account.error_class is not None and account.detail:
            detail = f"{detail} (the agent reported {account.error_class}: {account.detail})"
        return dataclasses.replace(account, error_class=error_class, detail=detail)

    mismatches = list(ledger.violations)
    mismatches += [
        f"{call.path}: the provider reported model {call.model_reported!r}, not {model.qualified}"
        for call in ledger.calls
        if call.model_reported is not None and not model_matches(call.model_reported, model)
    ]
    if mismatches:
        mismatches = list(dict.fromkeys(mismatches))  # the gateway already lists some of these
        return errored("model_mismatch", "the model gateway recorded: " + "; ".join(mismatches))
    if account.error_class is None and not any(200 <= call.status < 300 for call in ledger.calls):
        # Candidate code can answer from an in-process fake provider the gateway never sees. A run
        # that finished without one reply from the frozen model did not run on it (P3).
        return errored("model_mismatch", "the run completed with no model call answered through the model gateway")
    if account.error_class in (None, "model_mismatch"):
        return account
    if ledger.limit_reached:
        return errored("agent_error", f"model call limit ({max_calls}) reached")
    quota_codes = sorted({call.error_code for call in ledger.calls if call.error_code in QUOTA_ERROR_CODES})
    if quota_codes and account.error_class != "quota":
        return errored("quota", f"the model provider refused calls ({', '.join(quota_codes)})")
    return account


def _apply_team_check(account: _Account, ledger: TrialLedger | None) -> _Account:
    """The account after the controller recounts a team run's agents (D13).

    The runtime's own limit counters live where the agent can rewrite them, so they are advisory.
    Counted here instead: the distinct labels on the gateway's calls (calls with no usable label
    count as one more agent), against the team's cap plus its entry agent; and any agent trace the
    adapter found that no started agent accounts for. Either makes the trial team_violation, which
    outranks every class but model_mismatch (P3): tampering with the team's limits can't pay."""
    team = account.team
    if account.error_class == "model_mismatch":
        return account
    problems = []
    if team is None:
        # A single-agent run declares main only: a second label is an agent it started outside
        # any team (a `pi` from bash, say). Unlabelled calls are other frameworks', not counted.
        # Only on a run that is otherwise fine: one already errored (a malformed team record, say)
        # keeps its own, more specific class.
        labels = sorted({call.agent for call in ledger.calls if call.agent is not None}) if ledger else []
        if account.error_class is not None:
            labels = []
        if len(labels) > 1:
            problems.append(f"the gateway saw calls from {len(labels)} agents ({', '.join(labels)}); "
                            "a single-agent candidate declares only main")  # fmt: skip
    if team is not None and team.max_agents is not None and ledger is not None:
        labels = sorted({call.agent for call in ledger.calls if call.agent is not None})
        unlabelled = any(call.agent is None for call in ledger.calls)
        count = len(labels) + (1 if unlabelled else 0)
        if count > team.max_agents + 1:
            shown = ", ".join(labels) + (", and unlabelled calls" if unlabelled else "")
            problems.append(f"the gateway saw calls from {count} agents ({shown}); the team allows main plus "
                            f"max_agents_total = {team.max_agents}")  # fmt: skip
    if team is not None and team.unregistered:
        problems.append("agent traces the team runtime never started: " + ", ".join(team.unregistered))
    if team is not None:
        # A helper that ran to its end wrote a session; none means it ran without one (P6). One
        # stopped early may have had nothing to write, so that is only recorded.
        status = {agent.agent_id: agent.status for agent in team.agents}
        traceless = [agent for agent in team.missing if status.get(agent) == "completed"]
        if traceless:
            problems.append("helpers that completed but left no session: " + ", ".join(traceless))
        if team.tampered:
            problems.append("locked files changed during the run, so later agents started on other "
                            "settings: " + ", ".join(team.tampered))  # fmt: skip
    if not problems:
        return account
    detail = "team limits broken: " + "; ".join(problems)
    if account.error_class is not None and account.detail:
        detail = f"{detail} (the agent reported {account.error_class}: {account.detail})"
    return dataclasses.replace(account, error_class="team_violation", detail=detail)


def _lower_bound_note(ledger: TrialLedger) -> str:
    counts: dict[str, int] = {}
    for call in ledger.calls:
        if call.error_code in UNBILLED_ERROR_CODES:
            counts[call.error_code] = counts.get(call.error_code, 0) + 1
    listing = ", ".join(f"{count} {code}" for code, count in sorted(counts.items()))
    return f"spend is a lower bound: the gateway could not count the usage of some calls ({listing})"


def _ledger_to_dict(ledger: TrialLedger) -> dict[str, Any]:
    # The ledger holds no token and no key: GatewayCall records paths, models, statuses and usage.
    return {
        "calls": [{**asdict(call), "usage": asdict(call.usage)} for call in ledger.calls],
        "violations": list(ledger.violations),
        "limit_reached": ledger.limit_reached,
    }


def _agent_error(result: AgentResult) -> tuple[str, str]:
    """(error class, detail) of a run the agent itself reported as errored."""
    detail = result.error or ""
    error_class = result.error_class
    if error_class not in AGENT_ERROR_CLASSES:
        # Keep the unknown class visible to readers, but only report classes the rest of HIVE knows.
        if error_class is not None:
            detail = f"[unknown error_class {error_class!r}] {detail}"
        error_class = "agent_error"
    return error_class, detail


def _apply_load_check(
    error_class: str | None, detail: str, expected_extensions: Sequence[str], load_report: LoadReport | None
) -> tuple[str | None, str]:
    """The trial's (error class or None for completed, detail) after the controller's extension check."""
    if error_class == "model_mismatch":  # P3 outranks everything
        return error_class, detail
    # An errored run may have died before its extensions loaded (a timeout kill, a runner
    # crash, a framework that never started), so only an affirmative failure counts there.
    problem = load_problem(expected_extensions, load_report, run_errored=error_class is not None)
    if problem is None:
        return error_class, detail
    problem_class, problem_detail = problem
    # A throw explains a crash, but a timeout, quota or provider error happens around the
    # candidate's code rather than in it, and any other class is already the agent's own
    # account of an extension or model problem.
    if problem_class == "extension_error" and error_class not in (None, "agent_error"):
        return error_class, detail
    if error_class is not None and detail:
        # Keep the agent's own account: it may name a cause the load report does not.
        problem_detail = f"{problem_detail} (the agent reported {error_class}: {detail})"
    return problem_class, problem_detail


_TOKEN_FIELDS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")


def _result_field_problem(result: AgentResult) -> str | None:
    problems = []
    if not isinstance(result.final_text, str):
        problems.append(f"final_text is {type(result.final_text).__name__}, not str")
    for name in ("error", "error_class"):
        value = getattr(result, name)
        if value is not None and not isinstance(value, str):
            problems.append(f"{name} is {type(value).__name__}, not str or None")
    wall = result.wall_clock_s
    if isinstance(wall, bool) or not isinstance(wall, int | float) or not math.isfinite(wall) or wall < 0:
        problems.append(f"wall_clock_s {wall!r} is not a finite number >= 0")
    return "; ".join(problems) or None


def _checked_load_report(report: object) -> tuple[LoadReport | None, str | None]:
    """(load report to record, problem or None). Containers are normalized to tuples.

    Checked field by field because the report is written to outcome.json and its paths are
    used as keys by the load check: one bad value would abort the whole evaluation.
    """
    if report is None:
        return None, None
    if not isinstance(report, LoadReport):
        return None, f"load_report is {type(report).__name__}, not LoadReport or None"
    problems: list[str] = []
    extensions = _as_tuple(report.extensions)
    if extensions is None:
        problems.append(f"load_report.extensions is {type(report.extensions).__name__}, not a tuple")
        extensions = ()
    loads: list[ExtensionLoad] = []
    for index, load in enumerate(extensions):
        where = f"load_report.extensions[{index}]"
        if not isinstance(load, ExtensionLoad):
            problems.append(f"{where} is {type(load).__name__}, not ExtensionLoad")
            continue
        registered = _as_tuple(load.registered)
        if not isinstance(load.path, str):
            problems.append(f"{where}.path is {type(load.path).__name__}, not str")
        if not isinstance(load.loaded, bool):
            problems.append(f"{where}.loaded is {type(load.loaded).__name__}, not bool")
        if load.error is not None and not isinstance(load.error, str):
            problems.append(f"{where}.error is {type(load.error).__name__}, not str or None")
        if registered is None or not all(isinstance(entry, str) for entry in registered):
            problems.append(f"{where}.registered is not a tuple of str")
        else:
            loads.append(ExtensionLoad(path=load.path, loaded=load.loaded, error=load.error, registered=registered))
    runtime_errors = _as_tuple(report.runtime_errors)
    if runtime_errors is None or not all(isinstance(error, str) for error in runtime_errors):
        problems.append("load_report.runtime_errors is not a tuple of str")
    if problems:
        return None, "; ".join(problems)
    return LoadReport(extensions=tuple(loads), runtime_errors=runtime_errors), None


def _checked_team(team: object) -> tuple[TeamRecord | None, str | None]:
    """(the team record with its lists as tuples, None) or (None, the problem). It is written to
    outcome.json and rolled up in report.json, so a value that can't be serialized or summed would
    abort the whole evaluation."""
    if team is None:
        return None, None
    if not isinstance(team, TeamRecord):
        return None, f"team is {type(team).__name__}, not TeamRecord"
    agents = _as_tuple(team.agents)
    refusals = _as_tuple(team.refusals)
    problems = []
    if not isinstance(team.shape, str) or not team.shape:
        problems.append(f"team shape {team.shape!r} is not a non-empty string")
    if agents is None or not all(isinstance(agent, TeamAgent) for agent in agents):
        problems.append("team agents is not a sequence of TeamAgent")
        agents = ()
    for agent in agents:
        if not all(isinstance(value, str) for value in (agent.agent_id, agent.role, agent.status)):
            problems.append(f"team agent {agent.agent_id!r} has a non-string id, role or status")
        if agent.parent is not None and not isinstance(agent.parent, str):
            problems.append(f"team agent {agent.agent_id!r} parent {agent.parent!r} is not a string or None")
        if not _is_count(agent.depth):
            problems.append(f"team agent {agent.agent_id!r} depth {agent.depth!r} is not an int >= 0")
        for name in ("wall_clock_s", "blocked_s"):
            wall = getattr(agent, name)
            if wall is not None and (isinstance(wall, bool) or not isinstance(wall, (int, float))
                                     or not math.isfinite(wall) or wall < 0):  # fmt: skip
                problems.append(f"team agent {agent.agent_id!r} {name} {wall!r} is not a finite number >= 0")
    for name in ("coordination_tokens", "work_tokens", "answer_tokens", "messages"):
        if not _is_count(getattr(team, name)):
            problems.append(f"team {name} {getattr(team, name)!r} is not an int >= 0")
    if refusals is None or not all(isinstance(refusal, str) for refusal in refusals):
        problems.append("team refusals is not a sequence of strings")
    if team.max_agents is not None and not _is_count(team.max_agents):
        problems.append(f"team max_agents {team.max_agents!r} is not an int >= 0 or None")
    missing, unregistered, tampered = _as_tuple(team.missing), _as_tuple(team.unregistered), _as_tuple(team.tampered)
    for name, values in (("missing", missing), ("unregistered", unregistered), ("tampered", tampered)):
        if values is None or not all(isinstance(value, str) for value in values):
            problems.append(f"team {name} is not a sequence of strings")
    if problems:
        return None, "; ".join(problems)
    return dataclasses.replace(team, agents=agents, refusals=refusals, missing=missing, unregistered=unregistered,
                               tampered=tampered), None  # fmt: skip


def _is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _as_tuple(value: object) -> tuple[Any, ...] | None:
    # A list is the same data; a str is a sequence too, but never a list of entries.
    return tuple(value) if isinstance(value, tuple | list) else None


def _is_valid_cost(cost: object) -> bool:
    # bool is an int subclass, but True as a cost is an adapter bug, not $1.
    return not isinstance(cost, bool) and isinstance(cost, int | float) and math.isfinite(cost) and cost >= 0


def _checked_usage(usage: object) -> tuple[Usage, str | None]:
    """(usage to record, problem or None). Every field must be a finite number >= 0, tokens ints.

    When only the token counts are bad, a valid cost is kept: that money was still spent,
    and dropping it would understate the run's spend.
    """
    if not isinstance(usage, Usage):
        return Usage(), f"usage is {type(usage).__name__}, not Usage"
    problems = []
    for name in _TOKEN_FIELDS:
        value = getattr(usage, name)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            problems.append(f"{name} {value!r} is not an integer >= 0")
    cost = usage.cost_usd
    if not _is_valid_cost(cost):
        problems.append(f"cost_usd {cost!r} is not a finite number >= 0")
    if not problems:
        return usage, None
    kept = Usage(cost_usd=float(cost)) if _is_valid_cost(cost) else Usage()
    return kept, "; ".join(problems)


def _materialize_workspace(files: Mapping[str, str], workdir: Path) -> str | None:
    """Write the task's starting files into workdir. Returns a problem description, or None."""
    root = workdir.resolve()
    for relative, text in files.items():
        path = PurePath(relative)
        if path.is_absolute() or ".." in path.parts:
            return f"workspace path {relative!r} is absolute or leaves the workdir"
        target = (root / path).resolve()
        if target == root or not target.is_relative_to(root):
            return f"workspace path {relative!r} does not name a file inside the workdir"
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            # UTF-8 per the Task contract, never the locale's encoding.
            target.write_text(text, encoding="utf-8")
        # ValueError covers UnicodeEncodeError, e.g. a lone surrogate from surrogateescape decoding.
        except (OSError, TypeError, ValueError) as error:
            return f"could not write workspace file {relative!r}: {_describe(error)}"
    return None


def _grade_problem(grade: object) -> str | None:
    if not isinstance(grade, Grade):
        return f"grader returned {type(grade).__name__}, not Grade"
    reward = grade.reward
    # bool is an int subclass, but True as a reward is a grader bug, not 1.0.
    if isinstance(reward, bool) or not isinstance(reward, (int, float)):
        return f"reward {reward!r} is not a number"
    if not math.isfinite(reward) or not 0.0 <= reward <= 1.0:
        return f"reward {reward!r} is outside [0, 1]"
    return None


def _describe(error: BaseException) -> str:
    return f"{type(error).__name__}: {error}"


def _write_json(path: Path, data: Mapping[str, Any]) -> None:
    path.write_text(json.dumps(data, indent=2) + "\n")

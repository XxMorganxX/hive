"""The improvement loop and the experience-store writer (docs/FOUNDING_PRINCIPLES.md §6).

This is trusted controller code. It resolves every plug-in by name through
`hive.registry`, so it never imports a concrete agent, suite or overseer (P5). The
experiment config names the suite, model and overseer; the seed candidate names its
own agent adapter.

One run, in order:

1. Check the configuration before spending anything: split walls (P7), a non-empty
   search split, a valid seed, the provider's key for a real model, a fresh run
   directory, a temp dir outside any git checkout. Problems raise `LoopError`; a bad seed directory or plug-in name raises
   `CandidateError` or `RegistryError` from the layer that found it. Nothing has run yet
   in any of these cases.
2. Evaluate the seed on the search split. It becomes the first incumbent, and its cost
   calibrates the per-trial cost estimate used by every budget check after it (P12).
3. Each generation: stop if the next search evaluation is not expected to fit under the
   cap; brief the overseer with *copies* of the incumbent, its evidence and the recent
   children's diffs and traces (attempts), in temporary directories outside the repository;
   reject empty, invalid, unchanged, out-of-scope (a scoped child changed files its scope does
   not own, per the adapter's optional `scope_paths()`), duplicate or unjustified (no evidence
   cited) proposals without spending on them; skip the child's evaluation if the overseer's own spend left
   too little budget; otherwise evaluate the child on search and apply
   `hive.selection.decide` (P9).

   With `[overseer] scopes`, a generation makes one proposal per scope, each from its own
   copy of the brief with its scope's remit, and none sees another. Only as many scopes are
   proposed as their evaluations are expected to fit; children are evaluated in scope order
   while each fits; identical children are scored once; and the best child that clears the
   bar is promoted (`hive.selection.best_eligible`). Without scopes this is exactly one
   unscoped proposal per generation.
4. Score the seed and the final incumbent on the held-out split, once, at the very end,
   if the estimate fits. Nothing held-out is ever placed in a brief or a workspace (P7).

For every real provider (anything but `scripted`), the whole run happens inside one model
gateway (hive/gateway): the controller reads the provider key from the environment variable
fixed for that provider (OPENAI_API_KEY for openai), refuses to start without it, and hands it
only to the gateway. Each trial gets its own token, so the key never enters a trial process
and is never written under the run directory; run_meta.json records that the gateway was used.

Where trials execute is `[execution] backend`, opened once per run by hive.sandbox.open_backend
(the one entry point, P5) inside the gateway's lifetime. "docker" runs every trial in its own
container whose only network path is the gateway; "host" runs them as host processes, as
before, and the run is labelled unisolated in run_meta.json and summary.json (with a warning
when the agent could have been isolated). summary.json also counts trials with denied egress.

Every evaluation first re-hashes the candidate snapshot it is about to score. A snapshot
that changed on disk raises `LoopError` instead of being scored under a stale id (P4).

Spend is recorded trial by trial as `evaluate` reports it, so an evaluation cut short by
Ctrl-C or a crash still shows its real cost in run_meta.json.

Trial workdirs are agent-controlled, so the evidence copied into a brief skips anything that
is not a regular file, directory or symlink, or that can't be read, and lists what it
skipped in the evidence's SKIPPED_EVIDENCE_FILE instead of failing the run. The same filter
copies the attempts' traces, and only search evaluations under evals/ can become attempts:
`_check_search_evidence` refuses anything else before it is copied (P7).

The cap is estimate-gated, not exact: the loop never *starts* work it expects to push the
spend past `max_usd`, but a run can still overshoot by the estimate's error, and the
overseer's own spend is bounded only by the overseer's per-proposal limit.

Run directory, `<output_dir>/<experiment name>/<run id>/`:

    run_meta.json              config snapshot, versions, git commit, times, stop reason or
                               error, spend, and the process (pid, hostname) so a viewer can tell
                               a killed run from a live one; written at the start, rewritten after
                               every evaluation, proposal and generation boundary (spent_usd,
                               updated_at, generation_times [{generation, started_at, ended_at}]),
                               and again in a finally block; every JSON record is written through a
                               temp file and a rename, so it is never read half-written
    events.jsonl               append-only log, one JSON object per line {ts, kind, generation, ...}:
                               run_start, generation_start, proposal_done, eval_start, eval_done,
                               decision, heldout_done, run_end, or error
    candidates/<id>/           snapshot of every evaluated candidate, with lineage.json and, for a
                               child, diff_vs_parent.patch (unified diff of its content files
                               against its parent; neither file is part of the candidate's id)
    evals/gen-000/             the seed on search: report.json + trials/<task>/<n>/
    evals/gen-<NNN>/           the child evaluated in generation NNN (absent when not evaluated);
                               gen-<NNN>-<scope>/ per scope when [overseer] scopes is set
    overseer/gen-<NNN>/        workspace/ (copy of the overseer's workspace) + proposal.json (with
                               the overseer session's id, duration, turns and token usage when it
                               reports one) + transcript.jsonl (the session's transcript), or
                               transcript.MISSING saying why there is none;
                               gen-<NNN>-<scope>/ per scope, likewise
    heldout/seed/              the seed on held-out
    heldout/final/             the final incumbent on held-out (absent when it is the seed)
    crosssuite/<suite>/        another suite's evaluation of a candidate, written later by
                               `hive eval --suite <suite> --into <run dir>`: report.json,
                               execution.json, trials/
    generations.jsonl          one row per proposal (one per generation without scopes), appended
                               when its generation ends, with the generation's start and end times
    summary.json               the ExperimentSummary

Evaluations are stored per generation, not per candidate id as §6.1 sketches, because
the null control re-measures the same id every generation and `evaluate` refuses to
reuse an output directory.
"""

from __future__ import annotations

import datetime
import difflib
import hashlib
import json
import logging
import math
import platform
import re
import os
import shutil
import socket
import stat
import subprocess
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from hive.candidate import DIFF_VS_PARENT, Candidate, CandidateError, content_files, content_hash
from hive.config import ExperimentConfig, snapshot
from hive.contracts import (
    SPLITS,
    AgentAdapter,
    AttemptEvidence,
    Overseer,
    OverseerBrief,
    Proposal,
    Split,
    Suite,
)
from hive.citations import check_citations, describe_citation_rule
from hive.evaluate import REPORT_FILE, TRIALS_DIR, EvalReport, evaluate, safe_task_dirname
from hive.extensions import render_extension_guide
from hive.gateway import ModelGateway
from hive.registry import make_agent_adapter, make_overseer, make_suite
from hive.sandbox import DockerBackend, execution_record, open_backend, unisolated_warning
from hive.selection import Decision, best_eligible, decide, describe_rule

LOGGER = logging.getLogger("hive")

RUN_ID_FORMAT = "%Y%m%d-%H%M%S"
WORKSPACE_PREFIX = "hive-overseer-"
BRIEF_PREFIX = "hive-brief-"

RUN_META_FILE = "run_meta.json"
GENERATIONS_FILE = "generations.jsonl"
SUMMARY_FILE = "summary.json"
PROPOSAL_FILE = "proposal.json"
EVENTS_FILE = "events.jsonl"
TRANSCRIPT_FILE = "transcript.jsonl"
TRANSCRIPT_MISSING_FILE = "transcript.MISSING"
CANDIDATES_DIR = "candidates"
EVALS_DIR = "evals"
OVERSEER_DIR = "overseer"
HELDOUT_DIR = "heldout"
CROSSSUITE_DIR = "crosssuite"  # written by `hive eval --suite S --into RUN_DIR`, never by the loop
WORKSPACE_DIR = "workspace"
# Written into the brief's evidence dir when some trial files could not be copied. The space
# keeps it from colliding with a task directory: safe_task_dirname never produces one.
SKIPPED_EVIDENCE_FILE = "SKIPPED FILES.txt"
# Inside a brief bundle: one directory per earlier child (tasks/harness2-adoptions.md §1).
ATTEMPTS_DIR = "attempts"
DIFF_FILE = "diff.patch"
PARENT_REPORT_FILE = "parent_report.json"

SEED_ORIGIN = "seed"

STOPPED_COMPLETED = "completed"
STOPPED_BUDGET = "budget"

# What happened to a generation's proposal. Only "evaluated" spends on evaluation.
STATUS_EVALUATED = "evaluated"
STATUS_NO_PROPOSAL = "no_proposal"
STATUS_INVALID = "invalid"
STATUS_UNCHANGED = "unchanged"
STATUS_DUPLICATE = "duplicate"
STATUS_UNJUSTIFIED = "unjustified"  # the rationale cites no existing evidence (hive.citations)
STATUS_OVER_BUDGET = "over_budget"  # a valid child left unevaluated because the budget would not cover it
STATUS_OUT_OF_SCOPE = "out_of_scope"  # a scoped child changed files its scope does not own (D15)

# The run id becomes a directory name, so it must not be able to climb out of the experiment dir.
_SAFE_RUN_ID = re.compile(r"[A-Za-z0-9._-]+")
_REPO_ROOT = Path(__file__).resolve().parents[1]
_GIT_TIMEOUT_S = 10


class LoopError(Exception):
    """The experiment can't start, or can't continue without recording something false."""


def provider_key(config: ExperimentConfig) -> str | None:
    """The provider's API key from the controller's environment; None for the scripted provider.

    Raises LoopError when a real provider's key is missing, so a run fails before it creates
    anything. The key goes only to the gateway: never to a trial, a log or a file.
    """
    if not config.uses_gateway:
        return None
    variable = config.provider_key_env
    if variable is None:
        raise LoopError(f"provider {config.model.provider!r} has no known API key variable")
    if config.prices is None:
        raise LoopError(f"provider {config.model.provider!r} needs [model] prices: the gateway computes cost from them")
    if config.upstream_url is None:
        raise LoopError(f"provider {config.model.provider!r} needs [model] upstream_url")
    key = os.environ.get(variable, "").strip()
    if not key:
        raise LoopError(f"provider {config.model.provider!r} needs its API key in ${variable}, which is not set")
    return key


@contextmanager
def model_gateway(config: ExperimentConfig, key: str | None) -> Iterator[ModelGateway | None]:
    """The run's one model gateway, running for the duration; None for the scripted provider."""
    if key is None:
        yield None
        return
    with ModelGateway(model=config.model, prices=config.prices, upstream_url=config.upstream_url, upstream_key=key,
                      max_calls_per_trial=config.max_model_calls_per_trial) as gateway:  # fmt: skip
        yield gateway


def gateway_record(config: ExperimentConfig) -> dict[str, Any] | None:
    """What run_meta.json says about the gateway: where the key came from, never the key."""
    if not config.uses_gateway:
        return None
    return {"key_env": config.provider_key_env, "upstream_url": config.upstream_url,
            "max_calls_per_trial": config.max_model_calls_per_trial}  # fmt: skip


@dataclass(frozen=True)
class ExperimentSummary:
    run_dir: Path
    seed_id: str
    final_id: str
    seed_search_score: float
    final_search_score: float
    # {"seed": entry | None, "final": entry | None, "skipped_reason": str | None}; an entry
    # has candidate_id, selection_score, measured_mean and report (path).
    heldout: Mapping[str, Any]
    generations: tuple[Mapping[str, Any], ...]
    total_cost_usd: float
    stopped_reason: str  # STOPPED_COMPLETED | STOPPED_BUDGET
    # Where trials ran: {"backend", "isolated"}, plus denied-egress counts when sandboxed.
    execution: Mapping[str, Any] | None = None
    # [experiment] arm (seed | overseer | null | fixed:<shape>), or None when the config names none.
    arm: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_dir": str(self.run_dir),
            "seed_id": self.seed_id,
            "final_id": self.final_id,
            "seed_search_score": self.seed_search_score,
            "final_search_score": self.final_search_score,
            "heldout": dict(self.heldout),
            "generations": [dict(row) for row in self.generations],
            "total_cost_usd": self.total_cost_usd,
            "stopped_reason": self.stopped_reason,
            "execution": dict(self.execution) if self.execution is not None else None,
            "arm": self.arm,
        }


@dataclass(frozen=True)
class _Evaluated:
    """A candidate snapshot with one search-split evaluation of it."""

    candidate: Candidate
    report: EvalReport
    eval_dir: Path
    generation: int


@dataclass(frozen=True)
class _Attempt:
    """An evaluated child, its parent's evaluation, and what the controller decided."""

    name: str  # its directory name in a brief, the same as its evals/ and overseer/ directories
    generation: int
    scope: str | None
    child: _Evaluated
    parent: _Evaluated
    promoted: bool
    reason: str


@dataclass
class _Proposed:
    """One proposal of a generation while the generation runs: its row is filled in as it goes."""

    generation: int
    scope: str | None
    name: str  # its overseer/, evals/ and attempt directory name
    row: dict[str, Any]
    child: Candidate | None = None
    rationale: str = ""
    twin: _Proposed | None = None  # the identical child earlier in this generation, scored for both

    @property
    def label(self) -> str:
        return self.scope if self.scope is not None else f"generation {self.generation}"


def run_experiment(config: ExperimentConfig, *, run_id: str | None = None) -> ExperimentSummary:
    """Run the whole loop for one experiment config and return its summary.

    Configuration problems, including a real provider's missing API key, raise LoopError,
    CandidateError or RegistryError before anything is evaluated or the run dir is created. Any other exception, including a LoopError for a snapshot changed on disk,
    propagates after run_meta.json has recorded it.
    """
    if run_id is None:
        run_id = _utc_now().strftime(RUN_ID_FORMAT)
    if not _SAFE_RUN_ID.fullmatch(run_id) or run_id in (".", ".."):
        raise LoopError(f"run id must be a single path segment of letters, digits, '.', '_' or '-', got {run_id!r}")

    suite = make_suite(config.suite_name, config.suite_settings)
    overseer = make_overseer(config.overseer_kind, config.overseer_settings)
    seed = Candidate.load(config.seed_candidate)
    adapter = make_agent_adapter(seed.agent)
    _check_splits(suite)
    _check_temp_dir_outside_git()
    problems = adapter.validate(seed)
    if problems:
        listing = "; ".join(problems)
        raise LoopError(f"seed candidate {config.seed_candidate} is not valid for agent {seed.agent!r}: {listing}")

    _check_scopes(overseer, config.scopes)
    key = provider_key(config)  # before the run dir exists: a missing key leaves nothing behind
    if config.execution_backend == "host" and (warning := unisolated_warning(adapter)) is not None:
        LOGGER.warning(warning)
    if config.execution_backend != "host" and not getattr(adapter, "supports_sandbox", False):
        raise LoopError(f"agent {seed.agent!r} cannot run its trials in a container; use [execution] backend = \"host\"")

    run_dir = (Path(config.output_dir) / config.name / run_id).resolve()
    if run_dir.exists():
        raise LoopError(f"run directory {run_dir} already exists; choose another run id so runs never mix")
    with model_gateway(config, key) as gateway, open_backend(config.execution_backend, gateway) as sandbox:
        del key  # only the gateway holds it from here on
        return _run(config, run_id, run_dir, suite, overseer, adapter, seed, gateway, sandbox)


def _run(config: ExperimentConfig, run_id: str, run_dir: Path, suite: Suite, overseer: Overseer,
         adapter: AgentAdapter, seed: Candidate, gateway: ModelGateway | None,
         sandbox: DockerBackend | None = None) -> ExperimentSummary:  # fmt: skip
    run_dir.mkdir(parents=True)

    meta: dict[str, Any] = {
        "run_id": run_id,
        "config": snapshot(config),
        "seed_id": seed.id,
        "arm": config.arm,
        # HIVE-owned code that runs inside trials is part of the measuring instrument (P13).
        "agent_runtime_sha256": _runtime_hashes(adapter),
        "started_at": _utc_now().isoformat(),
        "ended_at": None,
        "stopped_reason": None,
        "error": None,
        "spent_usd": 0.0,
        "model_gateway": gateway_record(config),
        "execution": execution_record(config.execution_backend, sandbox),
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "git_commit": _git_commit(),
        "git_dirty": _git_dirty(),
        # A SIGKILLed run never reaches the finally block below, so ended_at stays null; the pid
        # and host let a viewer on the same machine check whether the run is still alive.
        "process": {"pid": os.getpid(), "hostname": socket.gethostname()},
        # Rewritten as the run goes (with spent_usd), so a viewer sees progress before the end.
        "updated_at": None,
        "generation_times": [],
    }
    experiment = _Experiment(config, run_dir, suite, overseer, adapter, gateway, sandbox, meta=meta)
    # Written now as well as at the end, so even a killed process leaves a record (P13).
    _write_json(run_dir / RUN_META_FILE, meta)
    experiment.event("run_start", None, run_id=run_id, seed_id=seed.id, arm=config.arm)
    try:
        summary = experiment.run(seed)
        meta["stopped_reason"] = summary.stopped_reason
        experiment.event("run_end", None, stopped_reason=summary.stopped_reason, final_id=summary.final_id,
                         spent_usd=experiment.spent_usd)  # fmt: skip
        return summary
    except BaseException as error:
        meta["error"] = repr(error)
        experiment.event("error", None, error=repr(error), spent_usd=experiment.spent_usd)
        raise
    finally:
        meta["ended_at"] = _utc_now().isoformat()
        meta["spent_usd"] = experiment.spent_usd
        meta["execution"] = execution_record(config.execution_backend, sandbox)  # now with the images checked
        _write_json(run_dir / RUN_META_FILE, meta)


class _Experiment:
    """The mutable state of one run: the incumbent, the spend and what has been evaluated."""

    def __init__(self, config: ExperimentConfig, run_dir: Path, suite: Suite, overseer: Overseer, adapter: AgentAdapter,
                 gateway: ModelGateway | None = None, sandbox: DockerBackend | None = None,
                 meta: dict[str, Any] | None = None):  # fmt: skip
        self.config = config
        self.meta = meta  # run_meta.json's contents, rewritten by checkpoint() as the run goes
        self.gateway = gateway  # every evaluation's trials go through it (None: scripted provider)
        self.sandbox = sandbox  # every trial runs in its own container (None: on the host)
        self.egress_trials = 0  # trials with denied egress, over every evaluation of the run
        self.egress_attempts = 0
        self.run_dir = run_dir
        self.suite = suite
        self.overseer = overseer
        self.adapter = adapter
        self.spent_usd = 0.0
        # Calibrated from the seed's search evaluation; 0.0 until then (P12).
        self.cost_per_trial_estimate = 0.0
        self.budget_exhausted = False
        self.rows: list[dict[str, Any]] = []
        # Candidate id -> its latest search evaluation, for duplicate detection.
        self.evaluated: dict[str, _Evaluated] = {}
        # Every evaluated child, in order: later briefs show the recent ones (§1).
        self.attempts: list[_Attempt] = []
        # The null control never edits and its rationale is fixed, so only a changing overseer is held to it.
        self.citations_required = config.require_citations and overseer.proposes_changes

    def run(self, seed: Candidate) -> ExperimentSummary:
        config = self.config
        LOGGER.info("run %s: suite %s, model %s, overseer %s", self.run_dir, config.suite_name,
                    config.model.qualified, self.overseer.name)  # fmt: skip
        seed_snapshot = self._snapshot_seed(seed)
        seed_eval = self._evaluate_search(seed_snapshot, generation=0)
        if seed_eval.report.n_trials:
            self.cost_per_trial_estimate = seed_eval.report.cost_usd / seed_eval.report.n_trials
        LOGGER.info("seed %s: search score %.4f", seed_snapshot.id, seed_eval.report.selection_score)

        incumbent = seed_eval
        stopped_reason = STOPPED_COMPLETED
        for generation in range(1, config.generations + 1):
            if not self._fits(self._estimate("search")):
                LOGGER.info("generation %d: another search evaluation (~$%.4f) would not fit under the cap "
                            "($%.4f spent of $%.4f); stopping", generation, self._estimate("search"),
                            self.spent_usd, config.max_usd)  # fmt: skip
                stopped_reason = STOPPED_BUDGET
                break
            incumbent = self._generation(generation, incumbent, seed_eval)
            if self.budget_exhausted:
                stopped_reason = STOPPED_BUDGET
                break

        heldout = self._heldout(seed_eval.candidate, incumbent.candidate)
        summary = ExperimentSummary(
            run_dir=self.run_dir,
            seed_id=seed_eval.candidate.id,
            final_id=incumbent.candidate.id,
            seed_search_score=seed_eval.report.selection_score,
            final_search_score=incumbent.report.selection_score,
            heldout=heldout,
            generations=tuple(self.rows),
            total_cost_usd=self.spent_usd,
            stopped_reason=stopped_reason,
            execution=self._execution_summary(),
            arm=config.arm,
        )
        _write_json(self.run_dir / SUMMARY_FILE, summary.to_dict())
        LOGGER.info("done: %s, final %s, spent $%.4f", stopped_reason, incumbent.candidate.id, self.spent_usd)
        return summary

    # --- live records ----------------------------------------------------------------------

    def event(self, kind: str, generation: int | None, **payload: Any) -> None:
        """Append one line to events.jsonl, closed (so flushed) at once: a viewer reads it live."""
        line = {"ts": _utc_now().isoformat(), "kind": kind, "generation": generation, **payload}
        with (self.run_dir / EVENTS_FILE).open("a") as handle:
            handle.write(json.dumps(line) + "\n")

    def checkpoint(self) -> None:
        """Rewrite run_meta.json with the spend so far."""
        if self.meta is None:
            return
        self.meta["spent_usd"] = self.spent_usd
        self.meta["updated_at"] = _utc_now().isoformat()
        _write_json(self.run_dir / RUN_META_FILE, self.meta)

    def _generation_time(self, generation: int) -> dict[str, Any]:
        """This generation's {generation, started_at, ended_at} entry in run_meta.json."""
        assert self.meta is not None
        times = self.meta["generation_times"]
        if not times or times[-1]["generation"] != generation:
            times.append({"generation": generation, "started_at": None, "ended_at": None})
        return times[-1]

    # --- candidates and evaluation -------------------------------------------------------

    def _snapshot_seed(self, seed: Candidate) -> Candidate:
        copy = seed.copy_to(self.run_dir / CANDIDATES_DIR / seed.id)
        if copy.lineage() is None:
            copy.write_lineage(parents=[], origin=SEED_ORIGIN, rationale=seed.description,
                               topology=self._topology(copy))  # fmt: skip
        return copy

    def _snapshot_child(self, child: Candidate, parent: Candidate, rationale: str) -> Candidate:
        destination = self.run_dir / CANDIDATES_DIR / child.id
        if destination.exists():
            # Same id, same content: keep the first lineage, which says where it really came from.
            return Candidate.load(destination)
        copy = child.copy_to(destination)
        copy.write_lineage(parents=[parent.id], origin=self.overseer.name, rationale=rationale,
                           topology=self._topology(copy))  # fmt: skip
        # Not content (hive.candidate ignores it), so the snapshot's id is unchanged.
        (destination / DIFF_VS_PARENT).write_text(_candidate_diff(parent.root, copy.root))
        return copy

    def _topology(self, candidate: Candidate) -> dict[str, Any] | None:
        """The adapter's description of the candidate's agents, recorded but never interpreted (P5)."""
        describe = getattr(self.adapter, "describe_topology", None)
        return describe(candidate) if describe is not None else None

    def _estimate(self, split: Split) -> float:
        """Expected cost of one evaluation on `split`, from the seed's measured cost per trial."""
        return self.cost_per_trial_estimate * len(self.suite.tasks(split)) * self.config.trials_per_task

    def _fits(self, expected_cost: float) -> bool:
        return self.spent_usd < self.config.max_usd and self.spent_usd + expected_cost <= self.config.max_usd

    def _evaluate(self, candidate: Candidate, split: Split, out_dir: Path, generation: int | None = None,
                  scope: str | None = None) -> EvalReport:  # fmt: skip
        _verify_intact(candidate)
        where = out_dir.relative_to(self.run_dir).as_posix() if out_dir.is_relative_to(self.run_dir) else str(out_dir)
        self.event("eval_start", generation, scope=scope, split=split, candidate_id=candidate.id, eval_dir=where,
                   n_tasks=len(self.suite.tasks(split)), trials_per_task=self.config.trials_per_task)  # fmt: skip
        spent_before = self.spent_usd
        report = evaluate(
            candidate,
            self.adapter,
            self.suite,
            split,
            model=self.config.model,
            agent_settings=self.config.agent_settings,
            trials_per_task=self.config.trials_per_task,
            out_dir=out_dir,
            concurrency=self.config.concurrency,
            # Per trial, not from the finished report: an aborted evaluation has still spent.
            on_trial_cost=self._record_trial_cost,
            gateway=self.gateway,
            sandbox=self.sandbox,
        )
        self.egress_trials += report.n_trials_with_denied_egress
        self.egress_attempts += report.egress_denied_attempts
        self.event("eval_done", generation, scope=scope, split=split, candidate_id=candidate.id, eval_dir=where,
                   selection_score=report.selection_score, measured_mean=report.measured_mean,
                   n_trials=report.n_trials, cost_usd=self.spent_usd - spent_before)  # fmt: skip
        self.checkpoint()
        return report

    def _execution_summary(self) -> dict[str, Any]:
        execution: dict[str, Any] = {"backend": self.config.execution_backend, "isolated": self.sandbox is not None}
        if self.sandbox is not None:
            execution.update(trials_with_denied_egress=self.egress_trials, egress_denied_attempts=self.egress_attempts)
        return execution

    def _record_trial_cost(self, cost_usd: float) -> None:
        self.spent_usd += cost_usd

    def _evaluate_search(self, candidate: Candidate, generation: int, name: str | None = None,
                         scope: str | None = None) -> _Evaluated:  # fmt: skip
        eval_dir = self.run_dir / EVALS_DIR / (name or _generation_dirname(generation))
        report = self._evaluate(candidate, "search", eval_dir, generation, scope)
        evaluated = _Evaluated(candidate=candidate, report=report, eval_dir=eval_dir, generation=generation)
        self.evaluated[candidate.id] = evaluated
        return evaluated

    # --- one generation ------------------------------------------------------------------

    def _generation(self, generation: int, incumbent: _Evaluated, seed: _Evaluated) -> _Evaluated:
        """One proposal per scope (one unscoped proposal without scopes), then evaluation and promotion.

        Every proposal is made before any child is evaluated, each from its own copy of the same
        brief, so no proposal sees another's (§2). Only as many scopes are proposed as their
        evaluations are expected to fit, so no overseer spend goes on a child that could never be
        scored (P12). Children are then evaluated in scope order while each still fits, an
        identical child is scored once (P4), and the best eligible child is promoted (P9).
        """
        scopes: list[str | None] = list(self.config.scopes) or [None]
        if self.meta is not None:
            self._generation_time(generation)["started_at"] = _utc_now().isoformat()
            self.checkpoint()
        self.event("generation_start", generation, incumbent_id=incumbent.candidate.id,
                   incumbent_score=incumbent.report.selection_score, scopes=[scope for scope in scopes if scope])  # fmt: skip
        affordable = self._evaluations_that_fit(len(scopes))
        proposed: list[_Proposed] = []
        first_by_id: dict[str, _Proposed] = {}  # child id -> the first proposal of it to be evaluated
        for index, scope in enumerate(scopes):
            if index >= affordable:
                proposed.append(self._unproposed(generation, scope, incumbent, affordable, len(scopes)))
                self.budget_exhausted = True
                continue
            entry = self._propose_child(generation, scope, incumbent, first_by_id)
            proposed.append(entry)
            if entry.row["status"] == STATUS_EVALUATED and entry.child is not None:
                first_by_id.setdefault(entry.child.id, entry)

        contenders: list[tuple[_Proposed, _Evaluated, Decision]] = []
        for entry in proposed:
            row = entry.row
            if row["status"] != STATUS_EVALUATED or entry.child is None:
                continue
            if not self._fits(self._estimate("search")):
                row["status"] = STATUS_OVER_BUDGET
                row["reason"] = (
                    f"a search evaluation (~${self._estimate('search'):.4f}) would not fit under the cap "
                    f"(${self.spent_usd:.4f} spent of ${self.config.max_usd:.4f}); not evaluated"
                )
                self.budget_exhausted = True
                continue
            snapshot_candidate = self._snapshot_child(entry.child, incumbent.candidate, entry.rationale)
            spent_before = self.spent_usd
            evaluated = self._evaluate_search(snapshot_candidate, generation, entry.name, entry.scope)
            decision = decide(evaluated.report, incumbent.report, seed.report, self.config.promotion_margin)
            row.update(
                child_selection_score=evaluated.report.selection_score,
                child_measured_mean=evaluated.report.measured_mean,
                reason=decision.reason,
                eval_cost_usd=self.spent_usd - spent_before,
            )
            contenders.append((entry, evaluated, decision))

        next_incumbent = self._promote(contenders, incumbent)
        started_at = ended_at = None
        if self.meta is not None:
            times = self._generation_time(generation)
            times["ended_at"] = _utc_now().isoformat()
            started_at, ended_at = times["started_at"], times["ended_at"]
        for entry in proposed:
            twin = entry.twin
            if twin is not None and twin.row["child_selection_score"] is not None:
                entry.row["child_selection_score"] = twin.row["child_selection_score"]
                entry.row["child_measured_mean"] = twin.row["child_measured_mean"]
            elif twin is not None:
                entry.row["reason"] += f"; the {twin.label} proposal was not evaluated either ({twin.row['status']})"
            entry.row["spent_usd"] = self.spent_usd
            entry.row["generation_started_at"], entry.row["generation_ended_at"] = started_at, ended_at
            self.rows.append(entry.row)
            with (self.run_dir / GENERATIONS_FILE).open("a") as handle:
                handle.write(json.dumps(entry.row) + "\n")
            LOGGER.info("generation %d%s: %s%s; %s", generation, f" ({entry.scope})" if entry.scope else "",
                        entry.row["status"], " (promoted)" if entry.row["promoted"] else "",
                        entry.row["reason"])  # fmt: skip
            row = entry.row
            self.event("decision", generation, scope=entry.scope, status=row["status"], child_id=row["child_id"],
                       child_selection_score=row["child_selection_score"], promoted=row["promoted"],
                       reason=row["reason"])  # fmt: skip
        self.checkpoint()
        return next_incumbent

    def _promote(self, contenders: list[tuple[_Proposed, _Evaluated, Decision]], incumbent: _Evaluated) -> _Evaluated:
        """Promote the best eligible child (hive.selection.best_eligible); record every child as an attempt."""
        winner = best_eligible([evaluated.report for _, evaluated, _ in contenders],
                               [decision for _, _, decision in contenders])  # fmt: skip
        next_incumbent = incumbent
        for index, (entry, evaluated, decision) in enumerate(contenders):
            promoted = index == winner
            entry.row["promoted"] = promoted
            if decision.promoted and not promoted:
                best_entry, best, _ = contenders[winner]
                comparison = decision.reason.removeprefix("promoted: ")
                if best.report.selection_score > evaluated.report.selection_score:
                    beaten = f"the {best_entry.label} child scored higher ({best.report.selection_score:.4f})"
                else:
                    beaten = f"the {best_entry.label} child tied it and was proposed first"
                entry.row["reason"] = f"not promoted: it cleared the bar, but {beaten}: {comparison}"
            self.attempts.append(
                _Attempt(name=entry.name, generation=entry.generation, scope=entry.scope, child=evaluated,
                         parent=incumbent, promoted=promoted, reason=entry.row["reason"])  # fmt: skip
            )
            if promoted:
                next_incumbent = evaluated
        return next_incumbent

    def _evaluations_that_fit(self, wanted: int) -> int:
        """How many of `wanted` search evaluations are expected to fit under the cap, all together."""
        estimate = self._estimate("search")
        fit = 0
        while fit < wanted and self._fits(estimate * (fit + 1)):
            fit += 1
        return fit

    def _new_row(self, generation: int, scope: str | None, incumbent: _Evaluated) -> dict[str, Any]:
        return {
            "generation": generation,
            "scope": scope,
            "overseer": self.overseer.name,
            "status": None,
            "child_id": None,
            "child_selection_score": None,
            "child_measured_mean": None,
            "incumbent_before": incumbent.candidate.id,
            "incumbent_score_before": incumbent.report.selection_score,
            "promoted": False,
            "reason": "",
            "rationale": "",
            "error": None,
            "overseer_cost_usd": 0.0,
            "eval_cost_usd": 0.0,
            "spent_usd": None,
            "citations": [],
            "cited_task_ids": [],
            "topology": None,  # the child's describe_topology, when the adapter gives one
        }

    def _unproposed(self, generation: int, scope: str | None, incumbent: _Evaluated, affordable: int,
                    wanted: int) -> _Proposed:  # fmt: skip
        row = self._new_row(generation, scope, incumbent)
        row["status"] = STATUS_OVER_BUDGET
        row["reason"] = (
            f"not proposed: only {affordable} of {wanted} search evaluations (~${self._estimate('search'):.4f} each) "
            f"fit under the cap (${self.spent_usd:.4f} spent of ${self.config.max_usd:.4f})"
        )
        return _Proposed(generation=generation, scope=scope, name=_record_name(generation, scope), row=row)

    def _propose_child(self, generation: int, scope: str | None, incumbent: _Evaluated,
                       first_by_id: Mapping[str, _Proposed]) -> _Proposed:  # fmt: skip
        """Brief the overseer, archive its workspace and check its child; nothing here is evaluated."""
        name = _record_name(generation, scope)
        record_dir = self.run_dir / OVERSEER_DIR / name
        record_dir.mkdir(parents=True)
        LOGGER.info("generation %d%s: asking overseer %s to improve %s", generation, f" ({scope})" if scope else "",
                    self.overseer.name, incumbent.candidate.id)  # fmt: skip
        # The overseer gets copies, never the run's own files: nothing it writes can change a
        # snapshot that is scored later or the evidence later generations are briefed with. Each
        # proposal gets its own copies, so one scope's overseer can't change what another reads.
        with tempfile.TemporaryDirectory(prefix=BRIEF_PREFIX, ignore_cleanup_errors=True) as bundle:
            brief = self._brief(Path(bundle).resolve(), incumbent, generation, scope)
            proposal, archived_candidate = self._propose(brief, record_dir)
        overseer_cost = _checked_cost(proposal, self.overseer.name)
        self.spent_usd += overseer_cost
        self.checkpoint()

        row = self._new_row(generation, scope, incumbent)
        row.update(rationale=proposal.rationale, error=proposal.error, overseer_cost_usd=overseer_cost)
        status, child, reason = self._classify(proposal, archived_candidate, incumbent.candidate, first_by_id, scope)
        if status == STATUS_EVALUATED and self.citations_required:
            check = check_citations(proposal.rationale, record_dir / WORKSPACE_DIR, self._task_ids_by_dirname())
            row["citations"], row["cited_task_ids"] = list(check.citations), list(check.task_ids)
            if not check.justified:
                status, reason = STATUS_UNJUSTIFIED, f"{check.problem}; not evaluated"
        row["status"], row["reason"] = status, reason
        twin = None
        if child is not None:
            row["child_id"] = child.id
            row["topology"] = self._topology(child)
        if status == STATUS_DUPLICATE and child.id in first_by_id:
            twin = first_by_id[child.id]  # scored below, once, for both
        elif status == STATUS_DUPLICATE:
            earlier = self.evaluated[child.id]
            row["child_selection_score"] = earlier.report.selection_score
            row["child_measured_mean"] = earlier.report.measured_mean
        self.event("proposal_done", generation, scope=scope, record=f"{OVERSEER_DIR}/{name}", status=status,
                   child_id=row["child_id"], cost_usd=overseer_cost, error=proposal.error)  # fmt: skip
        return _Proposed(generation=generation, scope=scope, name=name, row=row, child=child,
                         rationale=proposal.rationale, twin=twin)  # fmt: skip

    def _brief(self, bundle_dir: Path, incumbent: _Evaluated, generation: int, scope: str | None) -> OverseerBrief:
        """Copy the incumbent, its search report and traces, and the recent attempts into `bundle_dir`."""
        _check_search_evidence(incumbent.eval_dir, self.run_dir)
        shutil.copy2(incumbent.eval_dir / REPORT_FILE, bundle_dir / REPORT_FILE)
        evidence = incumbent.eval_dir / TRIALS_DIR
        if evidence.is_dir():
            _copy_brief_evidence(evidence, bundle_dir / TRIALS_DIR, f"generation {generation}")
        spec = self.adapter.extension_spec()
        return OverseerBrief(
            incumbent=incumbent.candidate.copy_to(bundle_dir / "incumbent"),
            metric=self.suite.metric(),
            suite_description=self.suite.describe(),
            valves=self.adapter.describe_valves(),
            selection_rule=self._selection_rule(),
            generation=generation,
            incumbent_report=bundle_dir / REPORT_FILE,
            evidence_dir=bundle_dir / TRIALS_DIR,
            evidence_origin=incumbent.eval_dir / TRIALS_DIR,
            history=[dict(row) for row in self.rows],
            # Rendered here, not by the adapter, so it reads the same for every framework (§5.2).
            extension_guide=render_extension_guide(spec),
            reference_dir=spec.reference_dir if spec is not None else None,
            attempts=self._brief_attempts(bundle_dir / ATTEMPTS_DIR),
            scope=scope,
        )

    def _selection_rule(self) -> str:
        """How a proposal is judged, in words: the promotion rule, plus the citation check when it applies."""
        rule = describe_rule(self.config.promotion_margin, proposals_per_generation=max(1, len(self.config.scopes)))
        if self.citations_required:
            rule = f"{rule.rstrip()}\n\n{describe_citation_rule().rstrip()}\n"
        return rule

    def _task_ids_by_dirname(self) -> dict[str, str]:
        """Search task ids by their trial directory name, to read the task out of a cited path."""
        return {safe_task_dirname(task.id): task.id for task in self.suite.tasks("search")}

    def _recent_attempts(self) -> list[_Attempt]:
        """The children of the last `attempt_evidence_generations` generations that evaluated any."""
        wanted = self.config.attempt_evidence_generations
        if wanted <= 0:
            return []
        generations = sorted({attempt.generation for attempt in self.attempts})[-wanted:]
        return [attempt for attempt in self.attempts if attempt.generation in generations]

    def _brief_attempts(self, root: Path) -> tuple[AttemptEvidence, ...]:
        """Copy each recent attempt's diff, reports and traces under `root` (§1).

        Only search evaluations under evals/ are ever copied, and each is checked (P7). The
        traces share one byte cap, filled newest first, so the oldest are the first left out;
        diffs and reports always go in.
        """
        attempts = self._recent_attempts()
        room = self.config.attempt_evidence_max_bytes
        traces_fit: set[str] = set()
        for attempt in reversed(attempts):
            size = _tree_size(attempt.child.eval_dir / TRIALS_DIR)
            if size <= room:
                room -= size
                traces_fit.add(attempt.name)

        copied = []
        for attempt in attempts:
            for evaluated in (attempt.child, attempt.parent):
                _check_search_evidence(evaluated.eval_dir, self.run_dir)
            target = root / attempt.name
            target.mkdir(parents=True)
            diff = _candidate_diff(attempt.parent.candidate.root, attempt.child.candidate.root)
            (target / DIFF_FILE).write_text(diff)
            shutil.copy2(attempt.child.eval_dir / REPORT_FILE, target / REPORT_FILE)
            shutil.copy2(attempt.parent.eval_dir / REPORT_FILE, target / PARENT_REPORT_FILE)
            trials = attempt.child.eval_dir / TRIALS_DIR
            evidence_dir: Path | None = None
            note = ""
            if attempt.name not in traces_fit:
                note = (
                    f"traces left out: the attempts' traces in this brief are capped at "
                    f"{self.config.attempt_evidence_max_bytes} bytes ([overseer] attempt_evidence_max_bytes), "
                    "filled newest first"
                )
            elif trials.is_dir():
                evidence_dir = target / TRIALS_DIR
                skipped = _copy_brief_evidence(trials, evidence_dir, f"attempt {attempt.name}")
                if skipped:
                    note = f"{len(skipped)} trial entries could not be copied; see {SKIPPED_EVIDENCE_FILE}"
            copied.append(
                AttemptEvidence(
                    name=attempt.name,
                    generation=attempt.generation,
                    scope=attempt.scope,
                    candidate_id=attempt.child.candidate.id,
                    parent_id=attempt.parent.candidate.id,
                    promoted=attempt.promoted,
                    reason=attempt.reason,
                    diff=target / DIFF_FILE,
                    report=target / REPORT_FILE,
                    parent_report=target / PARENT_REPORT_FILE,
                    evidence_dir=evidence_dir,
                    evidence_origin=trials,
                    note=note,
                )
            )
        return tuple(copied)

    def _propose(self, brief: OverseerBrief, record_dir: Path) -> tuple[Proposal, Path | None]:
        """Run the overseer in a fresh temp workspace, archive it, and map the child into the archive.

        The workspace lives outside the repository and the run directory: Claude Code walks up
        from its working directory loading CLAUDE.md and project settings, and inside the HIVE
        repo it would pick up instructions meant for HIVE's own developers.
        """
        workspace = Path(tempfile.mkdtemp(prefix=WORKSPACE_PREFIX)).resolve()
        archive = record_dir / WORKSPACE_DIR
        try:
            proposal = self.overseer.propose(brief, workspace)
            if not isinstance(proposal, Proposal):
                raise TypeError(f"overseer {self.overseer.name!r} returned {type(proposal).__name__}, not Proposal")
            # Resolve against the live workspace before it is removed; afterwards only the archive exists.
            relative = _relative_inside(proposal.candidate_dir, workspace)
        finally:
            # Kept even when the overseer crashed: the partial workspace is the evidence. Anything
            # uncopyable it left behind (a FIFO, an unreadable file) is listed, never fatal.
            skipped = _copy_evidence(workspace, archive)
            if skipped:
                (archive / SKIPPED_EVIDENCE_FILE).write_text("\n".join(skipped) + "\n")
                LOGGER.warning("overseer workspace: %d entries not archived: %s", len(skipped), "; ".join(skipped))
            shutil.rmtree(workspace, ignore_errors=True)

        archived_candidate = archive / relative if relative is not None else None
        transcript = self._archive_transcript(proposal, record_dir)
        session = proposal.session
        _write_json(
            record_dir / PROPOSAL_FILE,
            {
                "candidate_dir": str(proposal.candidate_dir) if proposal.candidate_dir is not None else None,
                "archived_candidate_dir": str(archived_candidate) if archived_candidate is not None else None,
                "rationale": proposal.rationale,
                "cost_usd": proposal.cost_usd,
                "error": proposal.error,
                # The overseer's own session (contracts.OverseerSession); null when it has none.
                "session_id": session.session_id if session is not None else None,
                "duration_s": session.duration_s if session is not None else None,
                "num_turns": session.num_turns if session is not None else None,
                "usage": dict(session.usage) if session is not None else None,
                "transcript": transcript,
            },
        )
        return proposal, archived_candidate

    def _archive_transcript(self, proposal: Proposal, record_dir: Path) -> str | None:
        """Copy the session transcript to TRANSCRIPT_FILE, or write TRANSCRIPT_MISSING_FILE saying why.

        Never raises: a lost transcript costs the record, not the run.
        """
        session = proposal.session
        if session is None:
            reason = f"overseer {self.overseer.name!r} reports no session"
        elif session.transcript is None:
            reason = session.transcript_missing_reason or "the overseer named no transcript"
        else:
            try:
                shutil.copyfile(session.transcript, record_dir / TRANSCRIPT_FILE)
                return TRANSCRIPT_FILE
            except OSError as error:
                reason = f"could not copy {session.transcript}: {error}"
        try:
            (record_dir / TRANSCRIPT_MISSING_FILE).write_text(reason + "\n")
        except OSError as error:
            LOGGER.warning("could not record the missing transcript (%s): %s", reason, error)
        return None

    def _classify(
        self, proposal: Proposal, archived_candidate: Path | None, incumbent: Candidate,
        first_by_id: Mapping[str, _Proposed], scope: str | None = None,
    ) -> tuple[str, Candidate | None, str]:
        """(status, loaded child or None, reason). Nothing here spends on evaluation."""
        if proposal.candidate_dir is None:
            return STATUS_NO_PROPOSAL, None, "the overseer returned no candidate"
        if archived_candidate is None:
            # The write fence is the workspace (P10): a child anywhere else is not the overseer's to propose.
            return STATUS_INVALID, None, f"proposed candidate {proposal.candidate_dir} is outside the overseer workspace"
        try:  # Candidate.load also refuses symlinks, which could reach outside the candidate

            child = Candidate.load(archived_candidate)
        except (CandidateError, OSError) as error:
            return STATUS_INVALID, None, f"candidate does not load: {error}"
        if child.agent != incumbent.agent:
            return STATUS_INVALID, child, f"candidate changed its agent from {incumbent.agent!r} to {child.agent!r}"
        problems = self.adapter.validate(child)
        if problems:
            return STATUS_INVALID, child, "candidate is not valid: " + "; ".join(problems)
        # The null control's copies are identical by design; re-measuring them is how it measures noise.
        if self.overseer.proposes_changes and child.id == incumbent.id:
            return STATUS_UNCHANGED, child, "candidate is identical to the incumbent; not evaluated"
        # A scoped proposal may change only what its scope owns, so a gain is credited to that scope (D15).
        scope_paths = getattr(self.adapter, "scope_paths", None)
        if scope is not None and scope_paths is not None:
            outside = out_of_scope_paths(scope, scope_paths(), incumbent.root, child.root)
            if outside:
                return STATUS_OUT_OF_SCOPE, child, (
                    f"the {scope} proposal changed files outside its scope: {', '.join(outside)}; not evaluated"
                )
        # Within one generation, identical children are scored once, the null control's included (§2).
        if child.id in first_by_id:
            return STATUS_DUPLICATE, child, (
                f"candidate is identical to the {first_by_id[child.id].label} proposal of this generation; "
                "evaluated once for both"
            )
        if self.overseer.proposes_changes and child.id in self.evaluated:
            earlier = self.evaluated[child.id].generation
            return STATUS_DUPLICATE, child, f"candidate was already evaluated in generation {earlier}; not re-evaluated"
        return STATUS_EVALUATED, child, ""

    # --- held-out ------------------------------------------------------------------------

    def _heldout(self, seed: Candidate, final: Candidate) -> dict[str, Any]:
        """Score the seed and the final incumbent on held-out, once. Never shown to an overseer (P7)."""
        result: dict[str, Any] = {"seed": None, "final": None, "skipped_reason": None}
        if not self.suite.tasks("heldout"):
            result["skipped_reason"] = "the suite has no held-out tasks"
        elif not self._fits(self._estimate("heldout")):
            result["skipped_reason"] = (
                f"budget: a held-out evaluation (~${self._estimate('heldout'):.4f}) would not fit under the cap "
                f"(spent ${self.spent_usd:.4f} of ${self.config.max_usd:.4f})"
            )
        else:
            result["seed"] = self._heldout_entry(seed, "seed")
            if final.id == seed.id:
                result["final"] = {**result["seed"], "same_report_as_seed": True}
            elif not self._fits(self._estimate("heldout")):
                result["skipped_reason"] = (
                    f"budget: after the seed's held-out evaluation, another (~${self._estimate('heldout'):.4f}) "
                    f"would not fit under the cap (spent ${self.spent_usd:.4f} of ${self.config.max_usd:.4f}); "
                    "the final incumbent was not scored on held-out"
                )
            else:
                result["final"] = {**self._heldout_entry(final, "final"), "same_report_as_seed": False}
        if result["skipped_reason"]:
            LOGGER.info("held-out: %s", result["skipped_reason"])
        return result

    def _heldout_entry(self, candidate: Candidate, label: str) -> dict[str, Any]:
        out_dir = self.run_dir / HELDOUT_DIR / label
        report = self._evaluate(candidate, "heldout", out_dir)
        LOGGER.info("held-out %s %s: score %.4f", label, candidate.id, report.selection_score)
        self.event("heldout_done", None, label=label, candidate_id=candidate.id,
                   selection_score=report.selection_score, measured_mean=report.measured_mean)  # fmt: skip
        return {
            "candidate_id": candidate.id,
            "selection_score": report.selection_score,
            "measured_mean": report.measured_mean,
            "report": str(out_dir / REPORT_FILE),
        }


def _check_splits(suite: Suite) -> None:
    """Split walls (P7): no task id in two splits, and something to search on."""
    seen: dict[str, str] = {}
    overlaps: list[str] = []
    for split in SPLITS:
        for task in suite.tasks(split):
            if task.id in seen and seen[task.id] != split:
                overlaps.append(f"{task.id!r} is in both {seen[task.id]!r} and {split!r}")
            seen.setdefault(task.id, split)
    if overlaps:
        raise LoopError(f"suite {suite.name!r} breaks the split walls: {'; '.join(overlaps)}")
    if not suite.tasks("search"):
        raise LoopError(f"suite {suite.name!r} has no tasks in the search split")


def _check_scopes(overseer: Overseer, scopes: tuple[str, ...]) -> None:
    """Scopes need an overseer that declares it can take them, with a remit for each (§2)."""
    if not scopes:
        return
    check = getattr(overseer, "check_scopes", None)
    if not callable(check):
        raise LoopError(
            f"overseer {overseer.name!r} does not support [overseer] scopes (it defines no check_scopes); "
            "remove scopes or use an overseer that gives each proposal its remit"
        )
    problems = check(list(scopes))
    if problems:
        raise LoopError(f"[overseer] scopes for overseer {overseer.name!r}: " + "; ".join(problems))


def _check_temp_dir_outside_git() -> None:
    """Overseer workspaces are temp dirs; inside a git checkout, Claude Code would load that repo's CLAUDE.md."""
    temp_root = Path(tempfile.gettempdir()).resolve()
    for directory in (temp_root, *temp_root.parents):
        if (directory / ".git").exists():
            raise LoopError(
                f"the temp dir {temp_root} is inside the git checkout {directory}; overseer workspaces must live "
                "outside any repository, so point TMPDIR somewhere else"
            )


def _verify_intact(candidate: Candidate) -> None:
    """A snapshot is scored under its id, so its files must still hash to that id (P4)."""
    if content_hash(candidate.root) != candidate.id:
        raise LoopError(
            f"candidate snapshot {candidate.id} changed on disk ({candidate.root}); refusing to score it under a stale id"
        )


def _checked_cost(proposal: Proposal, overseer_name: str) -> float:
    cost = proposal.cost_usd
    # A NaN would make every budget comparison False, so the cap would never trigger (P12).
    if isinstance(cost, bool) or not isinstance(cost, int | float) or not math.isfinite(cost) or cost < 0:
        raise ValueError(f"overseer {overseer_name!r} reported an invalid cost {cost!r}")
    return float(cost)


def _check_search_evidence(eval_dir: Path, run_dir: Path) -> None:
    """Brief evidence, the incumbent's and every attempt's, may come only from a search evaluation (P7).

    The evaluation must sit under evals/ and its report must say split "search". Children are
    never scored on held-out, so this can only fail through a controller bug; it is checked
    anyway, on what is actually about to be copied.
    """
    evals_root = (run_dir / EVALS_DIR).resolve()
    resolved = eval_dir.resolve()
    try:
        split = json.loads((eval_dir / REPORT_FILE).read_text()).get("split")
    except (OSError, ValueError, AttributeError) as error:
        raise LoopError(f"refusing to brief evidence from {eval_dir}: its report can't be read ({error})") from error
    if not resolved.is_relative_to(evals_root) or split != "search":
        raise LoopError(
            f"refusing to brief evidence from {eval_dir} (split {split!r}): brief evidence must be a search "
            f"evaluation under {evals_root}, never held-out (P7)"
        )


def changed_content_files(parent: Path, child: Path) -> dict[str, str]:
    """Each content file that differs between two candidate directories: "added", "removed" or "modified"."""
    parent_files = {relative.as_posix() for relative in content_files(parent)}
    child_files = {relative.as_posix() for relative in content_files(child)}
    changes: dict[str, str] = {}
    for relative in sorted(parent_files | child_files):
        if relative not in parent_files:
            changes[relative] = "added"
        elif relative not in child_files:
            changes[relative] = "removed"
        elif (parent / relative).read_bytes() != (child / relative).read_bytes():
            changes[relative] = "modified"
    return changes


def out_of_scope_paths(scope: str, scope_paths: Mapping[str, Sequence[str]], parent: Path, child: Path) -> list[str]:
    """The child's changes its scope does not own, as "<path> (<added|removed|modified>)" (D15).

    `scope_paths` is the adapter's `scope_paths()`: each named scope's paths. A file path is owned
    whole. A directory path ("agents/") owns the set of files in it: adding or removing one, but
    not editing an existing file's body, which stays with the scopes that name no paths. A scope
    the adapter does not name owns everything no named scope owns.
    """

    def owner(path: str, kind: str) -> str | None:
        for name, paths in scope_paths.items():
            for owned in paths:
                if owned.endswith("/"):
                    if path.startswith(owned) and kind != "modified":
                        return name
                elif path == owned:
                    return name
        return None

    expected = scope if scope in scope_paths else None
    return [f"{path} ({kind})" for path, kind in changed_content_files(parent, child).items()
            if owner(path, kind) != expected]  # fmt: skip


def _runtime_hashes(adapter: AgentAdapter) -> dict[str, str]:
    """sha256 of each HIVE-owned file the adapter runs inside trials, keyed by repo-relative path."""
    runtime_files = getattr(adapter, "runtime_files", None)
    hashes: dict[str, str] = {}
    for path in runtime_files() if runtime_files is not None else ():
        resolved = Path(path).resolve()
        key = resolved.relative_to(_REPO_ROOT).as_posix() if resolved.is_relative_to(_REPO_ROOT) else str(resolved)
        hashes[key] = hashlib.sha256(resolved.read_bytes()).hexdigest()
    return hashes


def _candidate_diff(parent: Path, child: Path) -> str:
    """A unified diff of two candidate directories' content files (lineage.json is not content)."""
    parent_files = {relative.as_posix() for relative in content_files(parent)}
    child_files = {relative.as_posix() for relative in content_files(child)}
    chunks: list[str] = []
    for relative in sorted(parent_files | child_files):
        before = (parent / relative).read_bytes() if relative in parent_files else None
        after = (child / relative).read_bytes() if relative in child_files else None
        if before == after:
            continue
        old_name = f"a/{relative}" if before is not None else "/dev/null"
        new_name = f"b/{relative}" if after is not None else "/dev/null"
        try:
            old_lines = before.decode().splitlines(keepends=True) if before is not None else []
            new_lines = after.decode().splitlines(keepends=True) if after is not None else []
        except UnicodeDecodeError:
            chunks.append(f"Binary files {old_name} and {new_name} differ\n")
            continue
        for line in difflib.unified_diff(old_lines, new_lines, fromfile=old_name, tofile=new_name):
            chunks.append(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n")
    return "".join(chunks)


def _tree_size(root: Path) -> int:
    """Bytes in the regular files under `root`, without following symlinks; 0 if it is absent."""
    total = 0
    for directory, _, filenames in os.walk(root):
        for name in filenames:
            try:
                status = (Path(directory) / name).lstat()
            except OSError:
                continue
            if stat.S_ISREG(status.st_mode):
                total += status.st_size
    return total


def _copy_brief_evidence(source: Path, destination: Path, label: str) -> list[str]:
    """`_copy_evidence` for a brief: anything left out is listed in the copy's SKIPPED_EVIDENCE_FILE."""
    skipped = _copy_evidence(source, destination)
    if skipped:
        LOGGER.warning("%s: skipped %d evidence entries the brief can't carry", label, len(skipped))
        destination.mkdir(exist_ok=True)
        note = "Not copied into this evidence (paths relative to this directory):\n\n"
        (destination / SKIPPED_EVIDENCE_FILE).write_text(note + "".join(f"{line}\n" for line in skipped))
    return skipped


def _copy_evidence(source: Path, destination: Path) -> list[str]:
    """Copy trial evidence for a brief; return one "path: reason" line per entry left out.

    Never raises for the evidence's contents: a FIFO, socket or chmod-000 file an agent left
    in its workdir must not decide whether the run continues. Symlinks are copied as links,
    so nothing outside the evidence is read through them. Reasons name paths relative to
    `source`, so the note gives the overseer no absolute path into the run directory.
    """
    skipped: list[str] = []

    def relative(path: str | Path) -> str:
        resolved = Path(path)
        return str(resolved.relative_to(source)) if resolved.is_relative_to(source) else resolved.name

    def without_absolute_paths(reason: str) -> str:
        for root in (source, destination):
            reason = reason.replace(f"{root}{os.sep}", "")
        return reason

    def ignore_special(directory: str, names: list[str]) -> set[str]:
        ignored: set[str] = set()
        for name in names:
            path = Path(directory) / name
            try:
                mode = path.lstat().st_mode
            except OSError as error:
                skipped.append(f"{relative(path)}: could not stat ({error.strerror or type(error).__name__})")
                ignored.add(name)
                continue
            # Copying a FIFO would block or fail, a socket or device can't be copied at all.
            if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode) or stat.S_ISLNK(mode)):
                skipped.append(f"{relative(path)}: not a regular file, directory or symlink")
                ignored.add(name)
        return ignored

    try:
        shutil.copytree(source, destination, symlinks=True, ignore=ignore_special)
    except shutil.Error as error:
        # copytree copies everything it can, then reports each failure (e.g. unreadable entries).
        for failed_source, _failed_destination, reason in error.args[0]:
            skipped.append(f"{relative(failed_source)}: {without_absolute_paths(str(reason))}")
    except OSError as error:  # the evidence root itself could not be read
        skipped.append(f".: {error.strerror or type(error).__name__}")
    return skipped


def _relative_inside(path: Path | None, root: Path) -> Path | None:
    """`path` relative to `root` when it lies inside it, else None."""
    if path is None:
        return None
    resolved = Path(path).resolve()
    return resolved.relative_to(root) if resolved.is_relative_to(root) else None


def _generation_dirname(generation: int) -> str:
    return f"gen-{generation:03d}"


def _record_name(generation: int, scope: str | None) -> str:
    """A proposal's directory name: gen-<NNN> when unscoped, gen-<NNN>-<scope> with scopes."""
    return _generation_dirname(generation) if scope is None else f"{_generation_dirname(generation)}-{scope}"


def _git_commit() -> str | None:
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=_REPO_ROOT,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=_GIT_TIMEOUT_S,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    commit = completed.stdout.strip()
    return commit if completed.returncode == 0 and commit else None


def _git_dirty() -> bool | None:
    """Whether the HIVE checkout had uncommitted changes, so a commit hash alone can't be trusted (P13)."""
    try:
        completed = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=_REPO_ROOT,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=_GIT_TIMEOUT_S,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return bool(completed.stdout.strip()) if completed.returncode == 0 else None


def _utc_now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def _write_json(path: Path, data: Mapping[str, Any]) -> None:
    """Write through a temp file and rename, so a viewer polling the file never reads half of it."""
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n")
    os.replace(temporary, path)

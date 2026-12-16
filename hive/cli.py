"""The `hive` command line: run an experiment, evaluate one candidate, or validate one.

    hive run CONFIG [--run-id ID] [--output-dir DIR]
    hive eval CONFIG [--candidate DIR] [--split SPLIT] [--trials K] [--output-dir DIR]
              [--suite NAME [--into RUN_DIR]]
    hive noise CONFIG --runs N [--trials K] [--output-dir DIR]
    hive validate CANDIDATE_DIR
    hive console [--experience DIR] [--host HOST] [--port N] [--open]

Exit codes: 0 success; 1 `validate` found problems; 2 a user error (bad config,
arguments, candidate or plug-in name), reported as one line on stderr with no
traceback. Anything else is a bug and keeps its traceback.

The CLI holds no tunables of its own: every number comes from the experiment config,
and the flags only override where outputs go or which candidate and split to score.

For a real provider, `run` and `eval` read the provider's key from its environment variable
(OPENAI_API_KEY for openai) and route every trial through one model gateway; a missing key
is a user error, reported before any output directory is created.

`noise` scores the unchanged seed N times on search, as `eval` would, and writes noise.json
(hive/noise.py) with the noise floor; it prints the suggested promotion_margin (the MDE, floored
at one score step) but never writes it into the config. It stops cleanly before a run that
would pass the config's `max_usd` and records the runs that fit, unless fewer than the minimum
finished, which is a user error. `run` warns, without failing, when no noise record backs the
margin.

`eval --suite NAME` scores on another suite than the config's, keeping everything else (model,
trials, backend); the config's suite settings apply only when NAME is its own suite. With
`--into RUN_DIR` the evaluation is filed in that run as RUN_DIR/crosssuite/NAME/ (report.json,
execution.json, trials/), so a final harness's cross-suite held-out score stays with its run.

All three run trials where `[execution] backend` says (hive/sandbox): `eval` writes the backend's
record to execution.json next to report.json, `noise` puts it in noise.json, and all three print
it. Docker being unavailable or an image missing is a user error, reported before anything runs.

`console` serves the run console (hive/console): a local, view-only page over the experience
directory that shows a run's climb, live while it runs. It never writes anything.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime
import json
import logging
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from hive.candidate import Candidate, CandidateError
from hive.config import ConfigError, ExperimentConfig, load_experiment
from hive.console.settings import DEFAULT_EXPERIENCE_DIR, DEFAULT_HOST, DEFAULT_PORT
from hive.console.store import ConsoleError
from hive.contracts import SPLITS
from hive.evaluate import REPORT_FILE, EvalReport, EvaluationError, evaluate
from hive.loop import (
    CROSSSUITE_DIR,
    LOGGER,
    RUN_ID_FORMAT,
    RUN_META_FILE,
    STOPPED_BUDGET,
    STOPPED_COMPLETED,
    ExperimentSummary,
    LoopError,
    model_gateway,
    provider_key,
    run_experiment,
)
from hive.noise import (
    MIN_RUNS,
    NOISE_SPLIT,
    RUNS_DIR,
    NoiseError,
    check_noise_arguments,
    model_label,
    new_noise_dir,
    next_run_fits,
    noise_record,
    noise_warnings,
    run_dirname,
    write_noise_record,
)
from hive.registry import RegistryError, make_agent_adapter, make_suite
from hive.sandbox import SandboxError, execution_record, open_backend, unisolated_warning

USER_ERRORS = (ConfigError, LoopError, RegistryError, CandidateError, EvaluationError, SandboxError, NoiseError,
               ConsoleError)
EXECUTION_FILE = "execution.json"

EXIT_OK = 0
EXIT_PROBLEMS = 1
EXIT_USER_ERROR = 2

EVAL_DIR_PREFIX = "eval-"


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exit_request:  # argparse exits on bad arguments and on --help
        return exit_request.code if isinstance(exit_request.code, int) else EXIT_USER_ERROR
    if args.command is None:
        parser.print_usage(sys.stderr)
        return EXIT_USER_ERROR

    # Bound to the current stderr on every call and removed afterwards, so repeated calls
    # (tests, or a caller embedding the CLI) never stack handlers or write to a stale stream.
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(message)s"))
    LOGGER.addHandler(handler)
    previous_level = LOGGER.level
    LOGGER.setLevel(logging.INFO)
    try:
        return args.handler(args)
    except USER_ERRORS as error:
        print(f"hive: error: {_one_line(error)}", file=sys.stderr)
        return EXIT_USER_ERROR
    finally:
        LOGGER.removeHandler(handler)
        LOGGER.setLevel(previous_level)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hive", description="Self-improving agent harnesses.")
    commands = parser.add_subparsers(dest="command")

    run = commands.add_parser("run", help="run an experiment: seed, improvement loop, held-out")
    run.add_argument("config", type=Path, help="experiment config (experiments/*.toml)")
    run.add_argument("--run-id", help="run directory name (default: UTC timestamp)")
    run.add_argument("--output-dir", type=Path, help="override the config's output_dir")
    run.set_defaults(handler=_run_command)

    eval_ = commands.add_parser("eval", help="evaluate one candidate once on one split")
    eval_.add_argument("config", type=Path, help="experiment config (experiments/*.toml)")
    eval_.add_argument("--candidate", type=Path, help="candidate directory (default: the config's seed)")
    eval_.add_argument("--split", choices=SPLITS, default="search", help="split to score (default: search)")
    eval_.add_argument("--trials", type=int, help="trials per task (default: the config's trials_per_task)")
    eval_.add_argument("--output-dir", type=Path, help="override the config's output_dir")
    eval_.add_argument("--suite", help="score on this suite instead of the config's (cross-suite evaluation)")
    eval_.add_argument("--into", type=Path, help="a run directory: write to RUN_DIR/crosssuite/SUITE/ (needs --suite)")
    eval_.set_defaults(handler=_eval_command)

    noise = commands.add_parser("noise", help="measure the noise floor: score the unchanged seed N times on search")
    noise.add_argument("config", type=Path, help="experiment config (experiments/*.toml)")
    noise.add_argument("--runs", type=int, required=True, help="evaluations of the seed (at least 3)")
    noise.add_argument("--trials", type=int, help="trials per task (default: the config's trials_per_task)")
    noise.add_argument("--output-dir", type=Path, help="override the config's output_dir")
    noise.set_defaults(handler=_noise_command)

    validate = commands.add_parser("validate", help="check that a candidate loads and its adapter accepts it")
    validate.add_argument("candidate", type=Path, help="candidate directory")
    validate.set_defaults(handler=_validate_command)

    console = commands.add_parser("console", help="serve the run console: a local, view-only page over the runs")
    console.add_argument("--experience", type=Path, default=Path(DEFAULT_EXPERIENCE_DIR),
                         help=f"experience directory to read (default: ./{DEFAULT_EXPERIENCE_DIR})")
    console.add_argument("--host", default=DEFAULT_HOST, help=f"address to listen on (default: {DEFAULT_HOST})")
    console.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"port (default: {DEFAULT_PORT}; 0 picks one)")
    console.add_argument("--open", action="store_true", help="open the page in the default browser")
    console.set_defaults(handler=_console_command)
    return parser


def _load_config(args: argparse.Namespace) -> ExperimentConfig:
    config = load_experiment(args.config)
    if args.output_dir is not None:
        config = dataclasses.replace(config, output_dir=args.output_dir.expanduser().resolve())
    return config


# --- hive run --------------------------------------------------------------------------------


def _run_command(args: argparse.Namespace) -> int:
    config = _load_config(args)
    for warning in noise_warnings(config):  # before any spend, so the author can stop and measure first
        LOGGER.warning(warning)
    summary = run_experiment(config, run_id=args.run_id)
    print(_format_summary(summary))
    return EXIT_OK


def _format_summary(summary: ExperimentSummary) -> str:
    promotions = sum(1 for row in summary.generations if row["promoted"])
    # One row per proposal: with [overseer] scopes a generation has several.
    generations = len({row["generation"] for row in summary.generations})
    proposals = f"{len(summary.generations)} proposals: " if len(summary.generations) != generations else ""
    lines = [
        f"search: seed {summary.seed_search_score:.4f} ({summary.seed_id}) -> "
        f"final {summary.final_search_score:.4f} ({summary.final_id})",
        f"held-out: {_format_heldout(summary.heldout)}",
        f"promotions: {promotions} of {generations} generations"
        + (f" ({proposals}{_format_statuses(summary)})" if summary.generations else ""),
        f"cost: ${summary.total_cost_usd:.2f} (stopped: {summary.stopped_reason})",
        f"execution: {_format_execution(summary.execution or {})}",
        f"run dir: {summary.run_dir}",
    ]
    return "\n".join(lines)


def _format_execution(execution) -> str:
    if not execution.get("isolated"):
        return f"{execution.get('backend', 'host')} (unisolated)"
    text = f"{execution['backend']} (isolated)"
    if "trials_with_denied_egress" in execution:
        text += (f", {execution['trials_with_denied_egress']} trial(s) with denied egress "
                 f"({execution['egress_denied_attempts']} attempt(s))")  # fmt: skip
    return text


def _format_heldout(heldout) -> str:
    parts = []
    for label in ("seed", "final"):
        entry = heldout.get(label)
        if entry is not None:
            same = " (same candidate as the seed)" if entry.get("same_report_as_seed") else ""
            parts.append(f"{label} {entry['selection_score']:.4f}{same}")
    if heldout.get("skipped_reason"):
        parts.append(f"skipped: {heldout['skipped_reason']}")
    return ", ".join(parts)


def _format_statuses(summary: ExperimentSummary) -> str:
    counts: dict[str, int] = {}
    for row in summary.generations:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    return ", ".join(f"{status} {count}" for status, count in counts.items())


# --- hive eval -------------------------------------------------------------------------------


def _eval_command(args: argparse.Namespace) -> int:
    config = _load_config(args)
    if args.suite is not None and args.suite != config.suite_name:
        # Another suite's settings are not this config's to give; it runs with its defaults.
        config = dataclasses.replace(config, suite_name=args.suite, suite_settings={})
    out_dir = config.output_dir / config.name / f"{EVAL_DIR_PREFIX}{_timestamp()}"
    if args.into is not None:
        out_dir = _crosssuite_dir(args.into, args.suite)
    candidate, adapter, suite, key = _prepare_evaluation(
        config, args.candidate if args.candidate is not None else config.seed_candidate
    )
    if out_dir.exists():
        raise EvaluationError(f"{out_dir} already exists; wait a second and run again")
    with model_gateway(config, key) as gateway, open_backend(config.execution_backend, gateway) as sandbox:
        del key  # only the gateway holds it from here on
        report = evaluate(
            candidate,
            adapter,
            suite,
            args.split,
            model=config.model,
            agent_settings=config.agent_settings,
            trials_per_task=args.trials if args.trials is not None else config.trials_per_task,
            out_dir=out_dir,
            concurrency=config.concurrency,
            gateway=gateway,
            sandbox=sandbox,
        )
        execution = execution_record(config.execution_backend, sandbox)
    (out_dir / EXECUTION_FILE).write_text(json.dumps(execution, indent=2) + "\n")
    print(_format_report(report, out_dir / REPORT_FILE))
    print(f"execution: {_format_execution(execution)}")
    if report.n_trials_with_denied_egress:
        print(f"denied egress: {report.n_trials_with_denied_egress} trial(s), {report.egress_denied_attempts} attempt(s)")
    return EXIT_OK


def _crosssuite_dir(run_dir: Path, suite_name: str | None) -> Path:
    """RUN_DIR/crosssuite/SUITE for `eval --into`, after checking RUN_DIR is a run's directory."""
    if suite_name is None:
        raise EvaluationError("--into needs --suite: the evaluation is filed under crosssuite/<suite>/")
    if not re.fullmatch(r"[A-Za-z0-9._-]+", suite_name) or suite_name in (".", ".."):
        raise EvaluationError(f"--suite {suite_name!r} is not a suite name")
    run_dir = run_dir.expanduser().resolve()
    if not (run_dir / RUN_META_FILE).is_file():
        raise EvaluationError(f"--into {run_dir} is not a run directory (it has no {RUN_META_FILE})")
    return run_dir / CROSSSUITE_DIR / suite_name


def _prepare_evaluation(config: ExperimentConfig, candidate_path: Path) -> tuple[Candidate, Any, Any, str | None]:
    """The candidate, its adapter, the suite and the provider key, every check made before any output exists."""
    candidate = Candidate.load(candidate_path)
    adapter = make_agent_adapter(candidate.agent)
    problems = adapter.validate(candidate)
    if problems:
        raise CandidateError(f"{candidate.root} is not a valid {candidate.agent!r} candidate: " + "; ".join(problems))
    suite = make_suite(config.suite_name, config.suite_settings)
    key = provider_key(config)  # a missing key is a user error, before anything is written
    if config.execution_backend == "host" and (warning := unisolated_warning(adapter)) is not None:
        LOGGER.warning(warning)
    return candidate, adapter, suite, key


def _timestamp() -> str:
    return datetime.datetime.now(datetime.UTC).strftime(RUN_ID_FORMAT)


def _format_report(report: EvalReport, report_path: Path) -> str:
    width = max([len("task")] + [len(task.task_id) for task in report.tasks])
    lines = [
        f"candidate {report.candidate_id} on {report.suite}/{report.split}, model {report.model}, "
        f"{report.trials_per_task} trial(s) per task",
        "",
        f"{'task':<{width}}  reward  measured  scored  errored",
    ]
    for task in report.tasks:
        measured = f"{task.measured_mean:.4f}" if task.measured_mean is not None else "-"
        lines.append(
            f"{task.task_id:<{width}}  {task.selection_reward:.4f}  {measured:<8}  {task.n_scored:<6}  {task.n_errored}"
        )
    measured_mean = f"{report.measured_mean:.4f}" if report.measured_mean is not None else "-"
    lines += [
        "",
        f"selection_score {report.selection_score:.4f}  measured_mean {measured_mean}  stderr {report.stderr:.4f}",
        f"trials {report.n_trials}  errored {report.n_errored}  cost ${report.cost_usd:.4f}",
        f"report: {report_path}",
    ]
    return "\n".join(lines)


# --- hive noise ------------------------------------------------------------------------------


def _noise_command(args: argparse.Namespace) -> int:
    config = _load_config(args)
    trials_per_task = args.trials if args.trials is not None else config.trials_per_task
    check_noise_arguments(runs=args.runs, trials_per_task=trials_per_task)
    candidate, adapter, suite, key = _prepare_evaluation(config, config.seed_candidate)

    measured_at = datetime.datetime.now(datetime.UTC)
    out_dir = new_noise_dir(config, measured_at.strftime(RUN_ID_FORMAT))
    if out_dir.exists():
        raise NoiseError(f"{out_dir} already exists; wait a second and run again")
    reports: list[EvalReport] = []
    stopped_reason = STOPPED_COMPLETED
    # One gateway and one backend for every run, as one `hive eval` would have, so the runs
    # differ only in the agent's own randomness.
    with model_gateway(config, key) as gateway, open_backend(config.execution_backend, gateway) as sandbox:
        del key  # only the gateway holds it from here on
        for index in range(1, args.runs + 1):
            run_costs = [report.cost_usd for report in reports]
            if not next_run_fits(run_costs, max_usd=config.max_usd):
                stopped_reason = STOPPED_BUDGET
                LOGGER.info("noise run %d of %d (~$%.4f) would not fit under max_usd $%.4f ($%.4f spent); stopping",
                            index, args.runs, max(run_costs), config.max_usd, sum(run_costs))  # fmt: skip
                break
            LOGGER.info("noise run %d of %d: %s on %s", index, args.runs, candidate.id, NOISE_SPLIT)
            reports.append(evaluate(
                candidate,
                adapter,
                suite,
                NOISE_SPLIT,
                model=config.model,
                agent_settings=config.agent_settings,
                trials_per_task=trials_per_task,
                out_dir=out_dir / RUNS_DIR / run_dirname(index),
                concurrency=config.concurrency,
                gateway=gateway,
                sandbox=sandbox,
            ))  # fmt: skip
        execution = execution_record(config.execution_backend, sandbox)
    if len(reports) < MIN_RUNS:  # only the cap can cut it short: --runs was checked against MIN_RUNS
        spent = sum(report.cost_usd for report in reports)
        dearest = max((report.cost_usd for report in reports), default=0.0)
        raise NoiseError(
            f"budget: {len(reports)} of {args.runs} runs completed before the next (~${dearest:.4f}) "
            f"would pass max_usd ${config.max_usd:.4f} (spent ${spent:.4f}), and a noise floor needs at least "
            f"{MIN_RUNS}; no noise.json written, the finished run(s) are in {out_dir / RUNS_DIR}. Raise max_usd "
            "or lower --trials"
        )
    report_paths = [f"{RUNS_DIR}/{run_dirname(index)}/{REPORT_FILE}" for index in range(1, len(reports) + 1)]
    record = noise_record(reports, config=config, seed_id=candidate.id, execution=execution,
                          report_paths=report_paths, measured_at=measured_at.isoformat(),
                          runs_requested=args.runs, stopped_reason=stopped_reason)  # fmt: skip
    print(_format_noise(record, write_noise_record(out_dir, record), max_usd=config.max_usd))
    return EXIT_OK


def _format_noise(record: dict[str, Any], path: Path, *, max_usd: float) -> str:
    flipping = [task["task_id"] for task in record["tasks"] if task["flips"]]
    runs = f"{record['runs']} runs"
    if record["stopped_reason"] == STOPPED_BUDGET:
        runs = f"{record['runs']} of {record['runs_requested']} runs (stopped: the next would pass max_usd ${max_usd:.2f})"
    floored = record["suggested_margin"] > record["mde"]
    lines = [
        f"noise floor of {record['seed_id']} on {record['suite']}/{record['split']}, model "
        f"{model_label(record['model'])}, {record['trials_per_task']} trial(s) per task, {runs}",
        "run scores: " + " ".join(f"{score:.4f}" for score in record["run_scores"]),
        f"mean {record['mean']:.4f}  sd {record['sd']:.4f} (rough: about ±{record['sd_relative_error']:.0%} "
        f"from {record['runs']} runs)  MDE {record['mde']:.4f} (= {record['z']:.2f} x sqrt(2) x sd)",
        f"tasks that flip: {record['n_flipping_tasks']} of {record['n_tasks']} ({record['flip_rate']:.0%})"
        + (f": {', '.join(flipping)}" if flipping else ""),
        f"trials {record['n_trials']}  errored {record['n_errored']}  cost ${record['cost_usd']:.4f}",
        f"execution: {_format_execution(record['execution'])}",
        f"noise: {path}",
        f"suggested promotion_margin: {record['suggested_margin']:.4f} ("
        + (f"the MDE floored at one score step, 1/{round(1 / record['score_step'])}; " if floored else "the MDE; ")
        + "set it in the experiment toml; noise.json is its evidence)",
    ]
    return "\n".join(lines)


# --- hive console ----------------------------------------------------------------------------


def _console_command(args: argparse.Namespace) -> int:
    from hive.console.server import make_server  # only `console` needs the HTTP server

    experience = args.experience.expanduser().resolve()
    server = make_server(experience, args.host, args.port)
    host, port = server.server_address[:2]
    url = f"http://{'localhost' if host in ('127.0.0.1', '::1') else host}:{port}/"
    print(f"run console for {experience}\n{url}  (Ctrl-C to stop)", flush=True)
    if args.open:
        import webbrowser

        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return EXIT_OK


# --- hive validate ---------------------------------------------------------------------------


def _validate_command(args: argparse.Namespace) -> int:
    candidate = Candidate.load(args.candidate)
    problems = make_agent_adapter(candidate.agent).validate(candidate)
    if not problems:
        print("OK")
        return EXIT_OK
    for problem in problems:
        print(f"- {problem}")
    return EXIT_PROBLEMS


def _one_line(error: Exception) -> str:
    if isinstance(error, ConfigError):
        return f"{error.source}: " + "; ".join(error.problems)
    lines = [line.strip() for line in str(error).splitlines() if line.strip()]
    return "; ".join(lines) or type(error).__name__

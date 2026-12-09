"""Every shipped experiment config must load and resolve, without running anything external."""

import dataclasses
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

import hive.agents.deepagents.adapter as deepagents_adapter
import hive.agents.pi.adapter as pi_adapter
import hive.agents.strands.adapter as strands_adapter
from hive.candidate import Candidate
from hive.config import load_experiment
from hive.registry import make_agent_adapter, make_overseer, make_suite
from hive.suites.task_checks import CHECKED_SUITES, checks_module, task_ids

REPO_ROOT = Path(__file__).resolve().parents[1]
EXPERIMENTS = sorted((REPO_ROOT / "experiments").glob("*.toml"))
# The phase 4 climb (tasks/eval-sets-and-first-climb.md): per suite, a claude_code arm and a null arm.
CLIMB_SUITES = ("python-functions", "bug-fix", "workspace-questions")
CLIMB_ARMS = [REPO_ROOT / "experiments" / f"pi-{suite}{arm}.toml" for suite in CLIMB_SUITES for arm in ("", "-null")]
# The fixed team arms (tasks/pi-team-topologies.md §7, D14): each pre-registered team seed is scored
# on search and then held-out once, with no climb, next to the single-agent seed of the same suite.
TEAM_SHAPES = ("manager-worker", "hierarchical", "peer", "self-decomposing")
TEAM_ARMS = [REPO_ROOT / "experiments" / f"pi-{suite}-team-{shape}.toml" for suite in CLIMB_SUITES for shape in TEAM_SHAPES]


@pytest.fixture(autouse=True)
def no_external_processes(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError(f"an experiment config tried to run a process: {args}")

    monkeypatch.setattr(subprocess, "run", refuse)
    monkeypatch.setattr(subprocess, "Popen", refuse)


def test_the_shipped_experiments_exist():
    assert {path.stem for path in EXPERIMENTS} >= {
        "pi-exact-answer",
        "dryrun-exact-answer",
        "dryrun-python-functions",
        "dryrun-bug-fix",
        "dryrun-workspace-questions",
        *(path.stem for path in CLIMB_ARMS),
        *(path.stem for path in TEAM_ARMS),
    }


@pytest.mark.parametrize("path", [*CLIMB_ARMS, *TEAM_ARMS], ids=lambda path: path.stem)
def test_every_pi_arm_runs_five_trials_per_task_under_a_150_call_cap(path):
    # D8 (tasks/pi-team-topologies.md): one k and one call cap for every arm of a suite.
    config = load_experiment(path)
    assert (config.trials_per_task, config.max_model_calls_per_trial) == (5, 150)


@pytest.mark.parametrize("path", CLIMB_ARMS, ids=lambda path: path.stem)
def test_climb_arms_use_the_planned_budget(path):
    config = load_experiment(path)
    # bug_fix was cut to 3 generations to fit the $20 OpenAI cap after the workspace_questions climb (2026-12-09).
    generations = 3 if path.stem.startswith("pi-bug-fix") else 5
    assert (config.generations, config.trials_per_task, config.max_usd) == (generations, 5, 8.0)
    assert config.scopes == ()
    assert config.execution_backend == "docker"
    assert Candidate.load(config.seed_candidate).agent == "pi"
    assert config.overseer_kind == ("null" if path.stem.endswith("-null") else "claude_code")
    assert config.arm == ("null" if path.stem.endswith("-null") else "overseer")


@pytest.mark.parametrize("path", TEAM_ARMS, ids=lambda path: path.stem)
def test_team_arms_score_their_fixed_team_seed_without_a_climb(path):
    config = load_experiment(path)
    shape = path.stem.split("-team-", 1)[1]
    assert config.arm == f"fixed:{shape}"
    assert config.generations == 0
    assert config.seed_candidate == REPO_ROOT / "harnesses" / f"pi-team-{shape}"
    seed = Candidate.load(config.seed_candidate)
    assert make_agent_adapter(seed.agent).describe_topology(seed)["shape"] == shape


@pytest.mark.parametrize("suite", CLIMB_SUITES)
def test_suite_arm_configs_differ_only_in_name_seed_arm_generations_scopes(suite):
    # D8 / P12: every arm of a suite shares the model, the agent settings (timeout included), the
    # suite, k, the call cap, the budget and the backend, so a difference in reward is the arm's.
    # The null arm also differs in its overseer: that is the treatment it controls for (P9).
    reference = load_experiment(REPO_ROOT / "experiments" / f"pi-{suite}.toml")
    arms = [REPO_ROOT / "experiments" / f"pi-{suite}-null.toml",
            *(REPO_ROOT / "experiments" / f"pi-{suite}-team-{shape}.toml" for shape in TEAM_SHAPES)]  # fmt: skip
    for path in arms:
        arm = load_experiment(path)
        normalized = dataclasses.replace(
            arm,
            name=reference.name,
            config_path=reference.config_path,
            seed_candidate=reference.seed_candidate,
            arm=reference.arm,
            generations=reference.generations,
            scopes=reference.scopes,
        )
        if arm.arm == "null":
            normalized = dataclasses.replace(
                normalized, overseer_kind=reference.overseer_kind, overseer_settings=reference.overseer_settings
            )
        assert normalized == reference, path.name


@pytest.mark.parametrize("suite", CLIMB_SUITES)
def test_the_null_arm_differs_from_the_overseer_arm_only_in_name_arm_and_overseer(suite):
    overseer_arm = load_experiment(REPO_ROOT / "experiments" / f"pi-{suite}.toml")
    null_arm = load_experiment(REPO_ROOT / "experiments" / f"pi-{suite}-null.toml")
    as_overseer_arm = dataclasses.replace(
        null_arm,
        name=overseer_arm.name,
        arm=overseer_arm.arm,
        config_path=overseer_arm.config_path,
        overseer_kind=overseer_arm.overseer_kind,
        overseer_settings=overseer_arm.overseer_settings,
    )
    assert as_overseer_arm == overseer_arm
    assert null_arm.overseer_settings == {}


@pytest.mark.parametrize("path", [p for p in EXPERIMENTS if p.stem.startswith("dryrun-")], ids=lambda path: path.stem)
def test_dry_run_seeds_script_only_search_tasks(path):
    # A seed that named validation or held-out tasks would leak them into every overseer workspace (P7).
    config = load_experiment(path)
    suite = make_suite(config.suite_name, config.suite_settings)
    search_ids = {task.id for task in suite.tasks("search")}
    script = tomllib.loads((config.seed_candidate / "responses.toml").read_text())
    scripted_ids = set(script.get("responses", {})) | set(script.get("files", {}))
    assert scripted_ids and scripted_ids <= search_ids


@pytest.mark.parametrize(
    "path",
    [p for p in EXPERIMENTS if p.stem.startswith("dryrun-") and load_experiment(p).suite_name in CHECKED_SUITES],
    ids=lambda path: path.stem,
)
def test_dry_run_seeds_name_only_tasks_their_suite_pins_to_search(path):
    # The split dealer keeps pinned tasks in search through every re-deal. Any task id the seed's
    # files mention, comments included (the overseer can read them), must be pinned, or a re-deal
    # could move it out of search.
    config = load_experiment(path)
    words = set(re.findall(r"[a-z][a-z0-9_]+", (config.seed_candidate / "responses.toml").read_text()))
    named = words & set(task_ids(config.suite_name))
    assert named and named <= set(checks_module(config.suite_name).PINNED_TO_SEARCH)


@pytest.mark.parametrize("path", EXPERIMENTS, ids=lambda path: path.stem)
def test_experiment_loads_and_its_seed_is_valid(path):
    config = load_experiment(path)
    assert config.name == path.stem
    seed = Candidate.load(config.seed_candidate)
    adapter = make_agent_adapter(seed.agent)
    assert adapter.validate(seed) == []


@pytest.mark.parametrize("path", EXPERIMENTS, ids=lambda path: path.stem)
def test_experiment_suite_and_overseer_resolve(path):
    config = load_experiment(path)
    suite = make_suite(config.suite_name, config.suite_settings)
    assert suite.tasks("search")
    make_overseer(config.overseer_kind, config.overseer_settings)


@pytest.mark.parametrize("path", EXPERIMENTS, ids=lambda path: path.stem)
def test_seed_adapter_builds_with_the_experiment_agent_settings(path, monkeypatch):
    # build() checks each pinned framework version by running the framework; record the pin instead.
    pinned: list[str] = []
    record = lambda binary, version: pinned.append(version)  # noqa: E731
    monkeypatch.setattr(pi_adapter, "check_pi_version", record)
    monkeypatch.setattr(deepagents_adapter, "check_deepagents_version", record)
    monkeypatch.setattr(strands_adapter, "check_strands_version", record)
    # Python framework adapters refuse to build an OpenAI run without a key; a placeholder suffices offline.
    monkeypatch.setenv("OPENAI_API_KEY", "sk-placeholder-not-used")
    config = load_experiment(path)
    seed = Candidate.load(config.seed_candidate)
    make_agent_adapter(seed.agent).build(seed, config.model, config.agent_settings)
    expected_pins = {"pi": ["0.75.3"], "deepagents": ["0.7.28"], "strands": ["1.61.1"]}
    assert pinned == expected_pins.get(seed.agent, [])


@pytest.mark.parametrize("path", EXPERIMENTS, ids=lambda path: path.stem)
def test_experiment_outputs_go_to_the_gitignored_experience_dir(path):
    assert load_experiment(path).output_dir == REPO_ROOT / "experience"


def test_dry_runs_spend_nothing():
    for path in EXPERIMENTS:
        if path.stem.startswith("dryrun-"):
            config = load_experiment(path)
            assert config.overseer_kind == "null"
            assert Candidate.load(config.seed_candidate).agent == "scripted"


@pytest.mark.parametrize("path", EXPERIMENTS, ids=lambda path: path.stem)
def test_framework_experiments_fix_low_thinking_and_dry_runs_leave_it_unset(path):
    # The reasoning-effort level is part of the frozen model (P3), so each config states it.
    expected = None if path.stem.startswith("dryrun-") else "low"
    assert load_experiment(path).model.thinking == expected


@pytest.mark.parametrize("path", EXPERIMENTS, ids=lambda path: path.stem)
def test_real_model_experiments_price_the_model_and_go_through_the_gateway(path):
    # Cost is a property of the model, computed by the gateway from [model] prices (P12).
    config = load_experiment(path)
    assert "prices" not in config.agent_settings
    if path.stem.startswith("dryrun-"):
        assert not config.uses_gateway
        return
    assert config.uses_gateway
    assert config.prices is not None and config.prices.input > 0 and config.prices.output > 0
    assert config.upstream_url == "https://api.openai.com"
    assert config.provider_key_env == "OPENAI_API_KEY"


@pytest.mark.parametrize("path", EXPERIMENTS, ids=lambda path: path.stem)
def test_experiment_scopes_are_ones_its_overseer_has_a_remit_for(path):
    config = load_experiment(path)
    if config.scopes:
        assert make_overseer(config.overseer_kind, config.overseer_settings).check_scopes(list(config.scopes)) == []


# Week 6-7 refinement (tasks/research-oversight.md, 2026-12-08): the team smoke showed the
# pre-registered manager, which has bash but no edit tools, rewriting files through the shell
# instead of delegating. The refined arm is that team with bash taken from the manager and
# nothing else changed, so a difference from fixed:manager-worker is the loophole's alone.
REFINED_SEED = REPO_ROOT / "harnesses" / "pi-team-manager-worker-strict"
REFINED_ARM = REPO_ROOT / "experiments" / "pi-bug-fix-team-manager-worker-strict.toml"


def test_the_refined_manager_worker_team_differs_from_its_parent_only_in_the_managers_bash():
    parent = Candidate.load(REPO_ROOT / "harnesses" / "pi-team-manager-worker")
    refined = Candidate.load(REFINED_SEED)
    assert "bash" in parent.valves["tools"]
    assert refined.valves["tools"] == [tool for tool in parent.valves["tools"] if tool != "bash"]
    for name in ("team.toml", "agents/worker.md", "agents/checker.md"):
        assert (REFINED_SEED / name).read_bytes() == (parent.root / name).read_bytes()
    assert make_agent_adapter(refined.agent).describe_topology(refined)["shape"] == "manager-worker"


def test_the_refined_arm_is_scored_like_the_pre_registered_one():
    reference = load_experiment(REPO_ROOT / "experiments" / "pi-bug-fix-team-manager-worker.toml")
    refined = load_experiment(REFINED_ARM)
    assert refined.arm == "fixed:manager-worker-strict"
    assert refined.seed_candidate == REFINED_SEED
    normalized = dataclasses.replace(refined, name=reference.name, config_path=reference.config_path,
                                     seed_candidate=reference.seed_candidate, arm=reference.arm)  # fmt: skip
    assert normalized == reference

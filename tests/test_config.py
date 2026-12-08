import json
import math
import tomllib
from pathlib import Path

import pytest

from hive.config import ConfigError, ExperimentConfig, load_experiment, snapshot
from hive.contracts import ModelSpec
from hive.pricing import Prices

SECTIONS = {
    "experiment": {"name": '"demo"', "seed_candidate": '"candidates/seed"'},
    "model": {"provider": '"openai"', "id": '"gpt-5-nano"', "thinking": '"low"', "prices": "{ input = 0.05, output = 0.40 }"},
    "suite": {"name": '"exact_answer"'},
    "loop": {"max_usd": "5.0"},
    "overseer": {"kind": '"null"'},
}


def render(sections: dict[str, dict[str, str]]) -> str:
    lines = []
    for section, values in sections.items():
        lines.append(f"[{section}]")
        lines.extend(f"{key} = {value}" for key, value in values.items())
        lines.append("")
    return "\n".join(lines)


def write_config(tmp_path: Path, overrides: dict[str, dict[str, str | None]] | None = None, extra: str = "") -> Path:
    """Write the minimal valid config with per-key overrides; a value of None deletes that key."""
    sections = {name: dict(values) for name, values in SECTIONS.items()}
    for section, values in (overrides or {}).items():
        target = sections.setdefault(section, {})
        for key, value in values.items():
            if value is None:
                target.pop(key, None)
            else:
                target[key] = value
    path = tmp_path / "experiments" / "demo.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(sections) + extra)
    return path


def problems_for(path: Path) -> list[str]:
    with pytest.raises(ConfigError) as caught:
        load_experiment(path)
    return caught.value.problems


# --- loading and defaults -------------------------------------------------------


def test_minimal_config_loads(tmp_path):
    config = load_experiment(write_config(tmp_path))
    assert isinstance(config, ExperimentConfig)
    assert config.name == "demo"


def test_evaluation_defaults_to_one_trial_and_no_concurrency(tmp_path):
    config = load_experiment(write_config(tmp_path))
    assert (config.trials_per_task, config.concurrency) == (1, 1)


def test_loop_defaults_to_one_generation_and_zero_margin(tmp_path):
    config = load_experiment(write_config(tmp_path))
    assert (config.generations, config.promotion_margin) == (1, 0.0)


def test_output_dir_defaults_to_experience_next_to_config(tmp_path):
    config = load_experiment(write_config(tmp_path))
    assert config.output_dir == (tmp_path / "experiments" / "experience").resolve()


def test_missing_plugin_sections_give_empty_settings(tmp_path):
    config = load_experiment(write_config(tmp_path))
    assert (config.agent_settings, config.suite_settings, config.overseer_settings) == ({}, {}, {})


def test_model_section_becomes_model_spec(tmp_path):
    config = load_experiment(write_config(tmp_path))
    assert config.model == ModelSpec(provider="openai", id="gpt-5-nano", thinking="low")


def test_a_scripted_provider_may_leave_thinking_unset(tmp_path):
    path = write_config(tmp_path, {"model": {"provider": '"scripted"', "id": '"none"', "thinking": None, "prices": None}})
    assert load_experiment(path).model.thinking is None


def test_model_thinking_flows_into_the_model_spec(tmp_path):
    config = load_experiment(write_config(tmp_path, {"model": {"thinking": '"low"'}}))
    assert config.model == ModelSpec(provider="openai", id="gpt-5-nano", thinking="low")


@pytest.mark.parametrize("value", ['""', '"  "', "1", "true"])
def test_model_thinking_must_be_a_non_empty_string(tmp_path, value):
    assert problems_for(write_config(tmp_path, {"model": {"thinking": value}})) == [
        "[model] thinking must be a non-empty string"
    ]


def test_config_path_is_absolute(tmp_path, monkeypatch):
    path = write_config(tmp_path)
    monkeypatch.chdir(tmp_path)
    config = load_experiment(Path("experiments/demo.toml"))
    assert config.config_path == path.resolve()


def test_load_accepts_string_path(tmp_path):
    config = load_experiment(str(write_config(tmp_path)))
    assert config.name == "demo"


# --- paths ----------------------------------------------------------------------


def test_relative_seed_candidate_resolves_against_config_directory_not_cwd(tmp_path, monkeypatch):
    path = write_config(tmp_path)
    monkeypatch.chdir(tmp_path)
    config = load_experiment(path)
    assert config.seed_candidate == (tmp_path / "experiments" / "candidates" / "seed").resolve()


def test_relative_output_dir_resolves_against_config_directory(tmp_path):
    config = load_experiment(write_config(tmp_path, {"experiment": {"output_dir": '"../runs"'}}))
    assert config.output_dir == (tmp_path / "runs").resolve()


def test_absolute_seed_candidate_is_kept(tmp_path):
    absolute = tmp_path / "elsewhere" / "seed"
    config = load_experiment(write_config(tmp_path, {"experiment": {"seed_candidate": json.dumps(str(absolute))}}))
    assert config.seed_candidate == absolute.resolve()


# --- plug-in settings -----------------------------------------------------------


def test_agent_section_becomes_agent_settings(tmp_path):
    config = load_experiment(write_config(tmp_path, {"agent": {"timeout_s": "120", "pi_version": '"0.75.3"'}}))
    assert config.agent_settings == {"timeout_s": 120, "pi_version": "0.75.3"}


def test_suite_name_is_separated_from_suite_settings(tmp_path):
    config = load_experiment(write_config(tmp_path, {"suite": {"limit": "3"}}))
    assert (config.suite_name, config.suite_settings) == ("exact_answer", {"limit": 3})


def test_overseer_kind_is_separated_from_overseer_settings(tmp_path):
    config = load_experiment(write_config(tmp_path, {"overseer": {"kind": '"claude_code"', "model": '"sonnet"'}}))
    assert (config.overseer_kind, config.overseer_settings) == ("claude_code", {"model": "sonnet"})


def test_plugin_sections_accept_arbitrary_keys(tmp_path):
    config = load_experiment(write_config(tmp_path, {"agent": {"anything_goes": "true"}}))
    assert config.agent_settings == {"anything_goes": True}


# --- explicit values ------------------------------------------------------------


def test_explicit_evaluation_and_loop_values_are_used(tmp_path):
    config = load_experiment(
        write_config(
            tmp_path,
            {
                "evaluation": {"trials_per_task": "3", "concurrency": "4"},
                "loop": {"generations": "5", "promotion_margin": "0.05", "max_usd": "12.5"},
            },
        )
    )
    assert (config.trials_per_task, config.concurrency, config.generations) == (3, 4, 5)
    assert (config.promotion_margin, config.max_usd) == (0.05, 12.5)


def test_zero_generations_is_allowed(tmp_path):
    config = load_experiment(write_config(tmp_path, {"loop": {"generations": "0"}}))
    assert config.generations == 0


def test_integer_is_accepted_where_float_expected(tmp_path):
    config = load_experiment(write_config(tmp_path, {"loop": {"max_usd": "5"}}))
    assert config.max_usd == 5.0 and isinstance(config.max_usd, float)


# --- file-level errors ----------------------------------------------------------


def test_missing_file_raises_config_error(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_experiment(tmp_path / "nope.toml")


def test_invalid_toml_raises_config_error(tmp_path):
    path = tmp_path / "broken.toml"
    path.write_text("[experiment\nname = ")
    with pytest.raises(ConfigError, match="TOML"):
        load_experiment(path)


def test_config_error_message_names_the_file(tmp_path):
    path = write_config(tmp_path, {"loop": {"max_usd": None}})
    with pytest.raises(ConfigError, match="demo.toml"):
        load_experiment(path)


# --- required values ------------------------------------------------------------


@pytest.mark.parametrize(
    ("section", "key"),
    [
        ("experiment", "name"),
        ("experiment", "seed_candidate"),
        ("model", "provider"),
        ("model", "id"),
        ("suite", "name"),
        ("loop", "max_usd"),
        ("overseer", "kind"),
    ],
)
def test_missing_required_key_is_reported(tmp_path, section, key):
    problems = problems_for(write_config(tmp_path, {section: {key: None}}))
    assert problems == [f"[{section}] {key} is required"]


def test_missing_required_section_reports_each_required_key(tmp_path):
    path = tmp_path / "c.toml"
    sections = {name: values for name, values in SECTIONS.items() if name != "model"}
    path.write_text(render(sections))
    assert problems_for(path) == ["[model] provider is required", "[model] id is required"]


@pytest.mark.parametrize(
    ("section", "key"),
    [("experiment", "name"), ("experiment", "seed_candidate"), ("model", "id"), ("suite", "name"), ("overseer", "kind")],
)
def test_empty_required_string_is_an_error(tmp_path, section, key):
    problems = problems_for(write_config(tmp_path, {section: {key: '""'}}))
    assert problems == [f"[{section}] {key} must be a non-empty string"]


@pytest.mark.parametrize(
    ("section", "key"),
    [("experiment", "name"), ("experiment", "output_dir"), ("model", "provider"), ("suite", "name"), ("overseer", "kind")],
)
def test_non_string_where_string_expected_is_an_error(tmp_path, section, key):
    problems = problems_for(write_config(tmp_path, {section: {key: "7"}}))
    assert problems == [f"[{section}] {key} must be a non-empty string"]


@pytest.mark.parametrize("name", ['"../escape"', '"a/b"', '"."', '".."', '"has space"'])
def test_experiment_name_must_be_a_single_safe_path_segment(tmp_path, name):
    problems = problems_for(write_config(tmp_path, {"experiment": {"name": name}}))
    assert len(problems) == 1 and problems[0].startswith("[experiment] name must be")


# --- numeric validation ---------------------------------------------------------


@pytest.mark.parametrize(("section", "key"), [("evaluation", "trials_per_task"), ("evaluation", "concurrency"), ("loop", "generations")])
def test_boolean_is_rejected_where_integer_expected(tmp_path, section, key):
    problems = problems_for(write_config(tmp_path, {section: {key: "true"}}))
    assert len(problems) == 1 and problems[0].startswith(f"[{section}] {key} must be an integer")


@pytest.mark.parametrize(("section", "key"), [("loop", "promotion_margin"), ("loop", "max_usd")])
def test_boolean_is_rejected_where_number_expected(tmp_path, section, key):
    problems = problems_for(write_config(tmp_path, {section: {key: "true"}}))
    assert len(problems) == 1 and problems[0].startswith(f"[{section}] {key} must be a number")


def test_float_is_rejected_where_integer_expected(tmp_path):
    problems = problems_for(write_config(tmp_path, {"evaluation": {"trials_per_task": "2.0"}}))
    assert len(problems) == 1 and problems[0].startswith("[evaluation] trials_per_task must be an integer")


def test_string_is_rejected_where_number_expected(tmp_path):
    problems = problems_for(write_config(tmp_path, {"loop": {"max_usd": '"5"'}}))
    assert len(problems) == 1 and problems[0].startswith("[loop] max_usd must be a number")


@pytest.mark.parametrize(
    ("section", "key", "value"),
    [
        ("evaluation", "trials_per_task", "0"),
        ("evaluation", "concurrency", "0"),
        ("loop", "generations", "-1"),
    ],
)
def test_integer_below_minimum_is_an_error(tmp_path, section, key, value):
    problems = problems_for(write_config(tmp_path, {section: {key: value}}))
    assert len(problems) == 1 and problems[0].startswith(f"[{section}] {key} must be an integer >=")


def test_negative_promotion_margin_is_an_error(tmp_path):
    problems = problems_for(write_config(tmp_path, {"loop": {"promotion_margin": "-0.1"}}))
    assert problems == ["[loop] promotion_margin must be a number >= 0, got -0.1"]


@pytest.mark.parametrize("value", ["0", "0.0", "-1.0"])
def test_non_positive_max_usd_is_an_error(tmp_path, value):
    problems = problems_for(write_config(tmp_path, {"loop": {"max_usd": value}}))
    assert len(problems) == 1 and problems[0].startswith("[loop] max_usd must be a number > 0")


@pytest.mark.parametrize(("key", "value"), [("max_usd", "inf"), ("max_usd", "nan"), ("promotion_margin", "nan"), ("promotion_margin", "inf")])
def test_non_finite_number_is_an_error(tmp_path, key, value):
    problems = problems_for(write_config(tmp_path, {"loop": {key: value}}))
    assert len(problems) == 1 and problems[0].startswith(f"[loop] {key} must be a finite number")


# --- unknown keys and sections --------------------------------------------------


def test_unknown_top_level_section_is_an_error(tmp_path):
    problems = problems_for(write_config(tmp_path, {"evalution": {"trials_per_task": "3"}}))
    assert len(problems) == 1 and "unknown section [evalution]" in problems[0]


def test_unknown_top_level_key_is_an_error(tmp_path):
    path = tmp_path / "c.toml"
    path.write_text("stray = 1\n" + render(SECTIONS))
    problems = problems_for(path)
    assert len(problems) == 1 and "unknown top-level key 'stray'" in problems[0]


@pytest.mark.parametrize(
    ("section", "key"),
    [("experiment", "seed"), ("model", "temperature"), ("evaluation", "trials"), ("loop", "max_dollars")],
)
def test_unknown_key_in_strict_section_is_an_error(tmp_path, section, key):
    problems = problems_for(write_config(tmp_path, {section: {key: "1"}}))
    assert problems == [f"[{section}] unknown key {key!r}"]


def test_unknown_key_does_not_fall_back_to_default_silently(tmp_path):
    problems = problems_for(write_config(tmp_path, {"evaluation": {"trial_per_task": "5"}}))
    assert problems == ["[evaluation] unknown key 'trial_per_task'"]


def test_section_that_is_not_a_table_is_an_error(tmp_path):
    path = tmp_path / "c.toml"
    sections = {name: values for name, values in SECTIONS.items() if name != "suite"}
    path.write_text('suite = "exact_answer"\n' + render(sections))
    assert problems_for(path) == ["[suite] must be a table"]


# --- error aggregation ----------------------------------------------------------


def test_all_problems_are_reported_together(tmp_path):
    path = write_config(
        tmp_path,
        {
            "experiment": {"name": None},
            "evaluation": {"trials_per_task": "true", "concurency": "2"},
            "loop": {"max_usd": None, "promotion_margin": "-1"},
            "bogus": {"x": "1"},
        },
    )
    problems = problems_for(path)
    assert len(problems) == 6


def test_config_error_message_lists_every_problem(tmp_path):
    path = write_config(tmp_path, {"experiment": {"name": None}, "loop": {"max_usd": None}})
    with pytest.raises(ConfigError) as caught:
        load_experiment(path)
    message = str(caught.value)
    assert "[experiment] name is required" in message and "[loop] max_usd is required" in message


# --- snapshot -------------------------------------------------------------------


def test_snapshot_is_json_serializable(tmp_path):
    config = load_experiment(
        write_config(
            tmp_path,
            {
                "agent": {"timeout_s": "120", "nested": "{ depth = 2, tags = ['a', 'b'] }"},
                "suite": {"started": "2026-10-19T08:00:00Z", "day": "2026-10-19", "at": "08:00:00"},
            },
        )
    )
    json.dumps(snapshot(config), allow_nan=False)


def test_snapshot_records_resolved_paths_as_strings(tmp_path):
    config = load_experiment(write_config(tmp_path))
    data = snapshot(config)
    assert data["seed_candidate"] == str(config.seed_candidate)
    assert data["output_dir"] == str(config.output_dir)
    assert data["config_path"] == str(config.config_path)


def test_snapshot_records_model_and_plugin_choices(tmp_path):
    config = load_experiment(write_config(tmp_path, {"suite": {"limit": "3"}}))
    data = snapshot(config)
    assert data["model"] == {"provider": "openai", "id": "gpt-5-nano", "thinking": "low"}
    assert (data["suite_name"], data["suite_settings"], data["overseer_kind"]) == ("exact_answer", {"limit": 3}, "null")


def test_snapshot_records_model_thinking(tmp_path):
    config = load_experiment(write_config(tmp_path, {"model": {"thinking": '"low"'}}))
    assert snapshot(config)["model"]["thinking"] == "low"


def test_snapshot_records_every_tunable(tmp_path):
    data = snapshot(load_experiment(write_config(tmp_path)))
    for key in ("trials_per_task", "concurrency", "generations", "promotion_margin", "max_usd", "name"):
        assert key in data


def test_snapshot_converts_non_finite_setting_to_string(tmp_path):
    config = load_experiment(write_config(tmp_path, {"agent": {"limit": "inf"}}))
    assert snapshot(config)["agent_settings"]["limit"] == "inf"
    assert math.isinf(config.agent_settings["limit"])


# --- path-valued plug-in settings -----------------------------------------------------------


def test_relative_file_and_dir_settings_resolve_against_the_config_file(tmp_path):
    path = write_config(
        tmp_path,
        {"suite": {"tasks_file": '"data/tasks.jsonl"'}, "agent": {"cache_dir": '"cache"'}},
    )
    config = load_experiment(path)
    assert config.suite_settings["tasks_file"] == str((path.parent / "data" / "tasks.jsonl").resolve())
    assert config.agent_settings["cache_dir"] == str((path.parent / "cache").resolve())


def test_absolute_path_settings_are_kept(tmp_path):
    absolute = tmp_path / "elsewhere" / "tasks.jsonl"
    config = load_experiment(write_config(tmp_path, {"suite": {"tasks_file": f'"{absolute}"'}}))
    assert config.suite_settings["tasks_file"] == str(absolute.resolve())


def test_settings_without_a_path_suffix_are_left_alone(tmp_path):
    # Binaries like pi_bin are looked up on PATH, not relative to the config.
    config = load_experiment(write_config(tmp_path, {"overseer": {"claude_bin": '"claude"', "model": '"sonnet"'}}))
    assert config.overseer_settings["claude_bin"] == "claude"
    assert config.overseer_settings["model"] == "sonnet"


def test_a_non_string_path_setting_is_a_problem(tmp_path):
    problems = problems_for(write_config(tmp_path, {"suite": {"tasks_file": "3"}}))
    assert any("tasks_file" in problem for problem in problems)


def test_relative_path_settings_resolve_against_the_config_file(tmp_path):
    # e.g. the interpreter of a framework's own venv: [agent] python_path = "../.venvs/strands/bin/python"
    path = write_config(tmp_path, {"agent": {"python_path": '"../.venvs/x/bin/python"'}})
    config = load_experiment(path)
    assert config.agent_settings["python_path"] == str((path.parent / ".." / ".venvs" / "x" / "bin" / "python").resolve())


def test_path_settings_keep_symlinks_so_a_venv_interpreter_stays_the_venv_interpreter(tmp_path):
    # .venvs/x/bin/python is a symlink to a base interpreter; following it would drop the venv.
    venv_bin = tmp_path / ".venvs" / "x" / "bin"
    venv_bin.mkdir(parents=True)
    base = tmp_path / "base-python"
    base.write_text("")
    (venv_bin / "python").symlink_to(base)
    path = write_config(tmp_path, {"agent": {"python_path": '"../.venvs/x/bin/python"'}})
    assert load_experiment(path).agent_settings["python_path"] == str(venv_bin / "python")


# --- the model gateway's settings: prices, upstream, call limit, provider key ---------------


def test_model_prices_are_parsed_into_the_config(tmp_path):
    config = load_experiment(write_config(tmp_path, {"model": {"prices": "{ input = 0.05, output = 0.40, cache_read = 0.005 }"}}))
    assert config.prices == Prices(input=0.05, output=0.40, cache_read=0.005)


def test_model_prices_are_required_for_a_real_provider(tmp_path):
    assert problems_for(write_config(tmp_path, {"model": {"prices": None}})) == [
        "[model] prices is required for provider 'openai': the gateway computes every trial's cost from it (P12)"
    ]


@pytest.mark.parametrize("table", ["{ input = 0.05 }", "{ input = -1, output = 1 }", "{ input = 1, output = 1, other = 2 }", '"cheap"'])
def test_invalid_model_prices_are_a_problem(tmp_path, table):
    [problem] = problems_for(write_config(tmp_path, {"model": {"prices": table}}))
    assert problem.startswith("[model] prices: ")


def test_scripted_provider_needs_no_prices_or_upstream(tmp_path):
    config = load_experiment(write_config(tmp_path, {"model": {"provider": '"scripted"', "id": '"none"', "prices": None}}))
    assert (config.prices, config.upstream_url, config.provider_key_env) == (None, None, None)


def test_scripted_provider_may_still_state_prices(tmp_path):
    config = load_experiment(write_config(tmp_path, {"model": {"provider": '"scripted"', "id": '"none"'}}))
    assert config.prices == Prices(input=0.05, output=0.40)


def test_upstream_url_defaults_by_provider(tmp_path):
    assert load_experiment(write_config(tmp_path)).upstream_url == "https://api.openai.com"


def test_upstream_url_can_be_set(tmp_path):
    config = load_experiment(write_config(tmp_path, {"model": {"upstream_url": '"http://127.0.0.1:9999/proxy"'}}))
    assert config.upstream_url == "http://127.0.0.1:9999/proxy"


@pytest.mark.parametrize("url", ['"ftp://example.com"', '"api.openai.com"', '"https://api.openai.com/v1"', '"https://api.openai.com/?a=1"', "3"])
def test_invalid_upstream_url_is_a_problem(tmp_path, url):
    [problem] = problems_for(write_config(tmp_path, {"model": {"upstream_url": url}}))
    assert problem.startswith("[model] upstream_url")


def test_the_provider_key_variable_is_fixed_by_provider(tmp_path):
    assert load_experiment(write_config(tmp_path)).provider_key_env == "OPENAI_API_KEY"


def test_the_provider_key_variable_cannot_be_configured(tmp_path):
    problems = problems_for(write_config(tmp_path, {"model": {"api_key_env": '"MY_KEY"'}}))
    assert problems == ["[model] unknown key 'api_key_env'"]


def test_an_unknown_provider_is_a_problem(tmp_path):
    assert problems_for(write_config(tmp_path, {"model": {"provider": '"acme"'}})) == [
        "[model] provider 'acme' is not supported; known providers: openai, scripted"
    ]


def test_max_model_calls_per_trial_defaults_to_50(tmp_path):
    assert load_experiment(write_config(tmp_path)).max_model_calls_per_trial == 50


def test_max_model_calls_per_trial_can_be_set(tmp_path):
    config = load_experiment(write_config(tmp_path, {"evaluation": {"max_model_calls_per_trial": "7"}}))
    assert config.max_model_calls_per_trial == 7


@pytest.mark.parametrize("value", ["0", "-1", "1.5", "true", '"9"'])
def test_max_model_calls_per_trial_must_be_a_positive_integer(tmp_path, value):
    assert problems_for(write_config(tmp_path, {"evaluation": {"max_model_calls_per_trial": value}})) == [
        f"[evaluation] max_model_calls_per_trial must be an integer >= 1, got {tomllib_value(value)!r}"
    ]


def tomllib_value(text: str):
    return tomllib.loads(f"v = {text}")["v"]


def test_agent_prices_are_rejected_with_a_pointer_to_model_prices(tmp_path):
    problems = problems_for(write_config(tmp_path, {"agent": {"prices": "{ input = 0.05, output = 0.40 }"}}))
    assert problems == ["[agent] prices moved to [model] prices: cost is a property of the model, computed by the gateway"]


def test_snapshot_records_prices_upstream_and_call_limit(tmp_path):
    data = snapshot(load_experiment(write_config(tmp_path)))
    assert data["prices"] == {"input": 0.05, "output": 0.40, "cache_read": 0.0, "cache_write": 0.0}
    assert data["upstream_url"] == "https://api.openai.com"
    assert data["max_model_calls_per_trial"] == 50
    json.dumps(data, allow_nan=False)



def test_a_real_provider_must_state_its_thinking_level(tmp_path):
    # Adapters and the gateway must agree on the effort sent on the wire; "unset" meant different things.
    problems = problems_for(write_config(tmp_path, {"model": {"thinking": None}}))
    assert any("thinking" in problem for problem in problems)


@pytest.mark.parametrize("level", ['"off"', '"none"', '"xhigh"', '"LOW"', '""'])
def test_thinking_must_be_a_level_every_framework_and_the_gateway_share(tmp_path, level):
    problems = problems_for(write_config(tmp_path, {"model": {"thinking": level}}))
    assert any("thinking" in problem for problem in problems)


@pytest.mark.parametrize("level", ["minimal", "low", "medium", "high"])
def test_shared_thinking_levels_load(tmp_path, level):
    assert load_experiment(write_config(tmp_path, {"model": {"thinking": f'"{level}"'}})).model.thinking == level


# --- the controller's [overseer] keys ----------------------------------------------------------


def test_attempt_evidence_defaults_to_the_last_two_generations(tmp_path):
    config = load_experiment(write_config(tmp_path))
    assert config.attempt_evidence_generations == 2
    assert config.attempt_evidence_max_bytes == 50_000_000


def test_attempt_evidence_settings_are_read_from_the_overseer_section(tmp_path):
    overrides = {"overseer": {"attempt_evidence_generations": "0", "attempt_evidence_max_bytes": "1_000"}}
    config = load_experiment(write_config(tmp_path, overrides))
    assert (config.attempt_evidence_generations, config.attempt_evidence_max_bytes) == (0, 1000)


def test_controller_keys_are_not_passed_to_the_overseer_plugin(tmp_path):
    overrides = {"overseer": {"kind": '"claude_code"', "model": '"sonnet"', "attempt_evidence_generations": "3"}}
    config = load_experiment(write_config(tmp_path, overrides))
    assert config.overseer_settings == {"model": "sonnet"}


@pytest.mark.parametrize(
    "key, value", [("attempt_evidence_generations", "-1"), ("attempt_evidence_generations", "true"),
                   ("attempt_evidence_max_bytes", "-5"), ("attempt_evidence_max_bytes", "1.5")],
)  # fmt: skip
def test_invalid_attempt_evidence_settings_are_problems(tmp_path, key, value):
    problems = problems_for(write_config(tmp_path, {"overseer": {key: value}}))
    assert any(key in problem for problem in problems)


def test_snapshot_records_the_attempt_evidence_settings(tmp_path):
    data = snapshot(load_experiment(write_config(tmp_path)))
    assert (data["attempt_evidence_generations"], data["attempt_evidence_max_bytes"]) == (2, 50_000_000)


def test_citations_are_required_by_default(tmp_path):
    assert load_experiment(write_config(tmp_path)).require_citations is True


def test_citations_can_be_turned_off(tmp_path):
    config = load_experiment(write_config(tmp_path, {"overseer": {"require_citations": "false"}}))
    assert config.require_citations is False
    assert "require_citations" not in config.overseer_settings


def test_require_citations_must_be_a_boolean(tmp_path):
    problems = problems_for(write_config(tmp_path, {"overseer": {"require_citations": '"yes"'}}))
    assert any("require_citations" in problem for problem in problems)


def test_scopes_default_to_none_for_one_unscoped_proposal(tmp_path):
    assert load_experiment(write_config(tmp_path)).scopes == ()


def test_scopes_are_read_in_order(tmp_path):
    config = load_experiment(write_config(tmp_path, {"overseer": {"scopes": '["topology", "single_agent"]'}}))
    assert config.scopes == ("topology", "single_agent")
    assert "scopes" not in config.overseer_settings
    assert snapshot(config)["scopes"] == ["topology", "single_agent"]


@pytest.mark.parametrize("value", ['"topology"', '["topology", "topology"]', '["../escape"]', '[""]', "[1]"])
def test_invalid_scopes_are_problems(tmp_path, value):
    problems = problems_for(write_config(tmp_path, {"overseer": {"scopes": value}}))
    assert any("scopes" in problem for problem in problems)


# --- [experiment] arm (pi-team-topologies §5, §7) ------------------------------------------------


@pytest.mark.parametrize("arm", ["seed", "overseer", "null", "fixed:manager-worker", "fixed:peer"])
def test_experiment_arm_is_loaded(tmp_path, arm):
    config = load_experiment(write_config(tmp_path, {"experiment": {"arm": f'"{arm}"'}}))
    assert config.arm == arm


def test_experiment_arm_defaults_to_none(tmp_path):
    assert load_experiment(write_config(tmp_path)).arm is None


@pytest.mark.parametrize("arm", ["", "fixed:", "fixed:Bad Shape", "team", "fixed"])
def test_experiment_arm_must_be_a_known_label(tmp_path, arm):
    problems = problems_for(write_config(tmp_path, {"experiment": {"arm": f'"{arm}"'}}))
    assert any("arm" in problem for problem in problems), problems

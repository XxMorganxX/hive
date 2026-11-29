"""[execution] backend: parsed strictly, defaulting to the host, recorded in the snapshot."""

from __future__ import annotations

import pytest

from hive.config import ExperimentConfig, load_experiment, snapshot
from hive.sandbox import BACKENDS, open_backend, unisolated_warning
from test_config import problems_for, write_config


def test_backend_defaults_to_host(tmp_path):
    assert load_experiment(write_config(tmp_path)).execution_backend == "host"


def test_hand_built_configs_default_to_host():
    field = ExperimentConfig.__dataclass_fields__["execution_backend"]
    assert field.default == "host"


@pytest.mark.parametrize("backend", BACKENDS)
def test_each_known_backend_loads(tmp_path, backend):
    config = load_experiment(write_config(tmp_path, {"execution": {"backend": f'"{backend}"'}}))
    assert config.execution_backend == backend


def test_an_unknown_backend_is_a_config_error(tmp_path):
    problems = problems_for(write_config(tmp_path, {"execution": {"backend": '"podman"'}}))
    assert any("[execution] backend" in problem and "podman" in problem for problem in problems)


def test_an_unknown_execution_key_is_a_typo(tmp_path):
    problems = problems_for(write_config(tmp_path, {"execution": {"backnd": '"docker"'}}))
    assert any("[execution] unknown key 'backnd'" in problem for problem in problems)


def test_a_non_string_backend_is_a_config_error(tmp_path):
    problems = problems_for(write_config(tmp_path, {"execution": {"backend": "1"}}))
    assert any("[execution] backend" in problem for problem in problems)


def test_snapshot_records_the_backend(tmp_path):
    config = load_experiment(write_config(tmp_path, {"execution": {"backend": '"docker"'}}))
    assert snapshot(config)["execution_backend"] == "docker"


def test_the_host_backend_is_no_backend():
    with open_backend("host", None) as backend:
        assert backend is None


def test_the_unisolated_warning_names_agents_that_could_be_isolated():
    class Containerizable:
        name = "pi"
        supports_sandbox = True

    class Scripted:
        name = "scripted"

    assert "pi" in unisolated_warning(Containerizable())
    assert unisolated_warning(Scripted()) is None


def test_real_run_experiments_isolate_trials_and_dry_runs_stay_on_the_host():
    from test_experiments import EXPERIMENTS

    for path in EXPERIMENTS:
        config = load_experiment(path)
        expected = "host" if path.stem.startswith("dryrun-") else "docker"
        assert config.execution_backend == expected, path.name

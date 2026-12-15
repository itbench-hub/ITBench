"""Tests for itbench.ansible."""

import configparser
import json
import sys
import uuid

from pathlib import Path
from unittest.mock import MagicMock, PropertyMock, patch

import pytest

from ansible.errors import AnsibleError
from ansible.parsing.vault import VaultLib, VaultSecret
from ansible_runner.exceptions import AnsibleRunnerException

from itbench.ansible import (
    AnsiblePlaybookError,
    AnsibleRunner,
    AnsibleRunnerInvocation,
    AnsibleVault,
    AnsibleVaultError,
    VaultEncryptedUnicode,
)
from itbench.ansible import runner as default_runner
from itbench.ansible import vault as default_vault
from itbench.repository import ITBenchRepository, repository
from itbench.run import DEFAULT_RUN_ID, ITBenchRun
from itbench.workspace import ITBenchWorkspace, workspace


def _result(rc: int = 0, output: str = "") -> MagicMock:
    result = MagicMock()
    result.rc = rc
    result.stdout.read.return_value = output
    return result


@pytest.fixture
def runner(tmp_path: Path) -> AnsibleRunner:
    return AnsibleRunner(ITBenchRepository(tmp_path / "repository"), ITBenchWorkspace(tmp_path / "workspace"))


@pytest.fixture
def vault_workspace(tmp_path: Path) -> ITBenchWorkspace:
    return ITBenchWorkspace(tmp_path / "workspace")


@pytest.fixture
def vault(vault_workspace: ITBenchWorkspace) -> AnsibleVault:
    return AnsibleVault(vault_workspace)


def test_the_default_runner_uses_the_repository_and_the_workspace() -> None:
    assert default_runner.project == repository.ansible_project
    assert default_runner.inventory == repository.inventory
    assert default_runner.config == repository.ansible_config
    trial = ITBenchRun().trial()
    assert default_runner.trial_workspace(trial).directory == workspace.runs.trial(trial).directory


def test_the_runner_takes_the_project_the_inventory_and_the_config_from_the_repository(
    runner: AnsibleRunner, tmp_path: Path
) -> None:
    assert runner.project == tmp_path / "repository" / "project"
    assert runner.inventory == tmp_path / "repository" / "inventory"
    assert runner.config == tmp_path / "repository" / "ansible.cfg"


def test_the_runner_takes_the_trial_directory_from_the_workspace(runner: AnsibleRunner, tmp_path: Path) -> None:
    trial = ITBenchRun(uuid.uuid4(), 5).trial(2)

    assert runner.trial_workspace(trial).directory == tmp_path / "workspace" / "runs" / str(trial.run.id) / "5" / "2"


def test_building_an_invocation_touches_nothing(runner: AnsibleRunner, tmp_path: Path) -> None:
    invocation = runner.invocation("my.yaml", extra_vars={"k": "v"}, tags=["t"], kubeconfig="/kube.conf")

    assert invocation.directory.name == invocation.id
    assert not (tmp_path / "workspace").exists()
    assert not (tmp_path / "repository").exists()


def test_an_invocation_defaults_to_the_default_trial(runner: AnsibleRunner) -> None:
    invocation = runner.invocation("my.yaml")

    assert invocation.trial == ITBenchRun().trial()
    assert invocation.directory == runner.trial_workspace(invocation.trial).invocation_directory(invocation.id)
    assert invocation.directory.parts[-6:-3] == (str(DEFAULT_RUN_ID), "0", "1")


def test_an_invocation_belongs_to_the_given_trial(runner: AnsibleRunner) -> None:
    trial = ITBenchRun(uuid.uuid4(), 5).trial(3)

    invocation = runner.invocation("my.yaml", trial)

    assert invocation.trial is trial
    assert invocation.directory == runner.trial_workspace(trial).invocations_directory / invocation.id


def test_every_invocation_has_its_own_id(runner: AnsibleRunner) -> None:
    first = runner.invocation("my.yaml")
    second = runner.invocation("my.yaml")

    assert first.id != second.id
    assert first.directory != second.directory
    assert len(first.id) == 36


def test_an_invocation_records_its_extra_vars_next_to_its_output(runner: AnsibleRunner) -> None:
    invocation = runner.invocation("my.yaml")

    assert invocation.extra_vars_file == invocation.directory / "extra_vars.json"


def test_an_invocation_is_immutable(runner: AnsibleRunner) -> None:
    invocation = runner.invocation("my.yaml", tags=["a", "b"])

    assert invocation.tags == ("a", "b")
    with pytest.raises(AttributeError):
        invocation.playbook = "other.yaml"  # type: ignore[misc]


def test_the_variables_hold_the_interpreter_the_trial_and_the_directories_of_the_trial(
    runner: AnsibleRunner,
) -> None:
    trial = ITBenchRun(uuid.uuid4(), 5).trial(2)
    trial_workspace = runner.trial_workspace(trial)

    variables = runner.invocation("my.yaml", trial).variables()

    assert variables == {
        "ansible_python_interpreter": sys.executable,
        **trial.variables(),
        "itbench_trial_workspace_directory": {
            "records": str(trial_workspace.directory),
            "passwords": str(trial_workspace.passwords_directory),
        },
    }
    assert variables["trial_number"] == 2
    assert variables["trial_run_id"] == str(trial.run.id)
    assert variables["trial_scenario"] == "5"


def test_extra_vars_override_the_variables_of_the_trial(runner: AnsibleRunner) -> None:
    variables = runner.invocation("my.yaml", extra_vars={"trial_number": 9, "k": "v"}).variables()

    assert variables["trial_number"] == 9
    assert variables["k"] == "v"


def test_the_environment_sets_the_ansible_config_of_the_repository(
    runner: AnsibleRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANSIBLE_CONFIG", raising=False)

    assert runner.invocation("my.yaml").environment()["ANSIBLE_CONFIG"] == str(runner.config)


def test_the_environment_keeps_an_ansible_config_that_is_already_set(
    runner: AnsibleRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANSIBLE_CONFIG", "/elsewhere/ansible.cfg")

    assert runner.invocation("my.yaml").environment()["ANSIBLE_CONFIG"] == "/elsewhere/ansible.cfg"


def test_the_environment_passes_the_kubeconfig(runner: AnsibleRunner, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("K8S_AUTH_KUBECONFIG", raising=False)

    assert runner.invocation("my.yaml", kubeconfig="/kube.conf").environment()["K8S_AUTH_KUBECONFIG"] == "/kube.conf"
    assert "K8S_AUTH_KUBECONFIG" not in runner.invocation("my.yaml").environment()


def test_run_calls_ansible_runner_with_the_project_the_inventory_and_the_playbook(runner: AnsibleRunner) -> None:
    invocation = runner.invocation("my.yaml", extra_vars={"k": "v"}, tags=["t1", "t2"], kubeconfig="/kube.conf")

    with patch("ansible_runner.run", return_value=_result()) as mock_run:
        invocation.run()

    kwargs = mock_run.call_args.kwargs
    assert kwargs["project_dir"] == str(runner.project)
    assert kwargs["inventory"] == str(runner.inventory)
    assert kwargs["playbook"] == "my.yaml"
    assert kwargs["extravars"] == invocation.variables()
    assert kwargs["cmdline"] == "--tags t1,t2"
    assert kwargs["envvars"] == invocation.environment()
    assert kwargs["quiet"] is True


def test_run_keeps_the_runner_state_out_of_the_ansible_project(runner: AnsibleRunner) -> None:
    invocation = runner.invocation("my.yaml")

    with patch("ansible_runner.run", return_value=_result()) as mock_run:
        invocation.run()

    kwargs = mock_run.call_args.kwargs
    assert Path(kwargs["private_data_dir"]) == invocation.directory
    assert Path(kwargs["artifact_dir"]) == invocation.directory
    assert Path(kwargs["private_data_dir"]) != runner.project


def test_run_without_tags_passes_no_cmdline(runner: AnsibleRunner) -> None:
    with patch("ansible_runner.run", return_value=_result()) as mock_run:
        runner.invocation("my.yaml").run()

    assert mock_run.call_args.kwargs["cmdline"] is None


def test_run_streams_the_output_when_verbose(runner: AnsibleRunner) -> None:
    with patch("ansible_runner.run", return_value=_result()) as mock_run:
        runner.invocation("my.yaml").run(verbose=True)

    assert mock_run.call_args.kwargs["quiet"] is False


def test_run_creates_the_trial_directories_and_records_the_extra_vars(runner: AnsibleRunner) -> None:
    trial = ITBenchRun(uuid.uuid4(), 5).trial(2)
    invocation = runner.invocation("my.yaml", trial, extra_vars={"cluster": {"kubeconfig": "/kube.conf"}, "n": 5})

    with patch("ansible_runner.run", return_value=_result()):
        invocation.run()

    trial_workspace = runner.trial_workspace(trial)
    assert trial_workspace.invocations_directory.is_dir()
    assert trial_workspace.passwords_directory.is_dir()
    assert invocation.directory.is_dir()
    assert json.loads(invocation.extra_vars_file.read_text(encoding="utf-8")) == {
        "cluster": {"kubeconfig": "/kube.conf"},
        "n": 5,
    }


def test_run_records_empty_extra_vars(runner: AnsibleRunner) -> None:
    invocation = runner.invocation("my.yaml")

    with patch("ansible_runner.run", return_value=_result()):
        invocation.run()

    assert json.loads(invocation.extra_vars_file.read_text(encoding="utf-8")) == {}


def test_run_returns_the_result_on_success(runner: AnsibleRunner) -> None:
    result = _result()

    with patch("ansible_runner.run", return_value=result):
        assert runner.invocation("my.yaml").run() is result


def test_run_raises_on_a_non_zero_return_code(runner: AnsibleRunner) -> None:
    with patch("ansible_runner.run", return_value=_result(rc=2)), pytest.raises(RuntimeError, match=r"my\.yaml"):
        runner.invocation("my.yaml").run()


def test_the_playbook_error_carries_the_captured_output(runner: AnsibleRunner) -> None:
    invocation = runner.invocation("my.yaml")
    result = _result(rc=2, output="TASK [boom] failed")

    with patch("ansible_runner.run", return_value=result), pytest.raises(AnsiblePlaybookError) as excinfo:
        invocation.run()

    assert excinfo.value.rc == 2
    assert excinfo.value.playbook == "my.yaml"
    assert excinfo.value.output == "TASK [boom] failed"
    assert excinfo.value.artifact_dir == invocation.directory
    result.stdout.close.assert_called_once()


def test_the_playbook_error_has_no_output_when_it_was_streamed(runner: AnsibleRunner) -> None:
    result = _result(rc=2, output="already streamed")

    with patch("ansible_runner.run", return_value=result), pytest.raises(AnsiblePlaybookError) as excinfo:
        runner.invocation("my.yaml").run(verbose=True)

    assert excinfo.value.output == ""


def test_the_playbook_error_has_no_output_when_the_stdout_is_missing(runner: AnsibleRunner) -> None:
    result = _result(rc=2)
    type(result).stdout = PropertyMock(side_effect=AnsibleRunnerException("stdout missing"))

    with patch("ansible_runner.run", return_value=result), pytest.raises(AnsiblePlaybookError) as excinfo:
        runner.invocation("my.yaml").run()

    assert excinfo.value.output == ""


def test_an_invocation_can_be_built_from_the_dataclass_directly(runner: AnsibleRunner) -> None:
    trial = ITBenchRun().trial()

    invocation = AnsibleRunnerInvocation(runner=runner, playbook="my.yaml", trial=trial)

    assert invocation.extra_vars == {}
    assert invocation.tags == ()
    assert invocation.kubeconfig is None


def test_the_vault_password_is_in_the_passwords_directory_of_the_workspace(vault: AnsibleVault, tmp_path: Path) -> None:
    assert vault.password_file == tmp_path / "workspace" / "passwords" / "ansible-vault"


def test_the_default_vault_uses_the_workspace() -> None:
    assert default_vault.password_file == workspace.passwords.ansible_vault


def test_the_vault_password_file_is_the_one_ansible_cfg_names() -> None:
    config = configparser.ConfigParser()
    config.read(repository.ansible_config, encoding="utf-8")

    named = Path(config["defaults"]["vault_password_file"]).expanduser()

    assert named == default_vault.password_file


def test_encrypt_returns_an_ansible_vault_string(vault: AnsibleVault, vault_workspace: ITBenchWorkspace) -> None:
    vault_workspace.passwords.create_ansible_vault()

    encrypted = vault.encrypt("mysecret")

    assert isinstance(encrypted, VaultEncryptedUnicode)
    assert encrypted.startswith("$ANSIBLE_VAULT;")
    assert encrypted.endswith("\n")


def test_encrypt_is_decryptable_with_the_password_of_the_workspace(
    vault: AnsibleVault, vault_workspace: ITBenchWorkspace
) -> None:
    vault_workspace.passwords.create_ansible_vault()
    password = vault_workspace.passwords.read_ansible_vault()
    assert password

    encrypted = vault.encrypt("my-access-key")

    lib = VaultLib(secrets=[("default", VaultSecret(password.encode()))])
    assert lib.decrypt(encrypted).decode() == "my-access-key"


def test_encrypt_follows_a_replaced_password(vault: AnsibleVault, vault_workspace: ITBenchWorkspace) -> None:
    passwords = vault_workspace.passwords
    passwords.create_ansible_vault()
    first = passwords.read_ansible_vault()
    assert first

    passwords.create_ansible_vault(force=True)

    assert passwords.read_ansible_vault() != first
    old = VaultLib(secrets=[("default", VaultSecret(first.encode()))])
    with pytest.raises(AnsibleError):
        old.decrypt(vault.encrypt("mysecret"))


def test_encrypt_without_a_password_file_raises(vault: AnsibleVault, tmp_path: Path) -> None:
    with pytest.raises(AnsibleVaultError, match="itbench generate passwords ansible-vault") as excinfo:
        vault.encrypt("mysecret")

    assert excinfo.value.password_file == tmp_path / "workspace" / "passwords" / "ansible-vault"
    assert str(excinfo.value.password_file) in str(excinfo.value)


def test_dump_formats_an_encrypted_value_with_the_vault_tag() -> None:
    data = {
        "aws_region": "us-east-1",
        "aws_access_key_id": VaultEncryptedUnicode("$ANSIBLE_VAULT;1.1;AES256\n313233\n"),
    }

    result = AnsibleVault.dump(data)

    assert result.startswith("---\n")
    assert "aws_region: us-east-1\n" in result
    assert "aws_access_key_id: !vault |\n  $ANSIBLE_VAULT;1.1;AES256\n  313233\n" in result

import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import bootstrap_voice_input
from scripts.bootstrap_voice_input import BootstrapError, bootstrap


class BootstrapRunner:
    def __init__(
        self, *, portaudio_installed=True, reject_central=False,
        fail_display_install=False, missing_group=None,
    ):
        self.commands = []
        self.portaudio_installed = portaudio_installed
        self.reject_central = reject_central
        self.fail_display_install = fail_display_install
        self.missing_group = missing_group

    def __call__(self, command, **kwargs):
        command = list(command)
        self.commands.append(command)
        if self.fail_display_install and "spidev==3.8" in command:
            raise subprocess.CalledProcessError(1, command)
        if command[:2] == ["getent", "group"] and command[-1] == self.missing_group:
            return subprocess.CompletedProcess(command, 2, stdout="", stderr="")
        if command[0] == "dpkg-query":
            return subprocess.CompletedProcess(
                command,
                0 if self.portaudio_installed else 1,
                stdout="install ok installed" if self.portaudio_installed else "",
                stderr="",
            )
        if command[0] == "install":
            if "-d" in command:
                for directory in command[command.index("--mode") + 2:]:
                    Path(directory).mkdir(parents=True, exist_ok=True)
            else:
                shutil.copyfile(command[-2], command[-1])
        if command[0] == "runuser" and any("SecureVoiceTransport" in value for value in command):
            if self.reject_central:
                raise subprocess.CalledProcessError(1, command)
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")


@pytest.fixture
def setup(tmp_path):
    root = tmp_path / "target"
    python = root / "opt/mina/current/bin/python"
    python.parent.mkdir(parents=True)
    python.write_bytes(b"python")
    python.chmod(0o755)
    unit = root / "etc/systemd/system/mina-voice-input.service"
    unit.parent.mkdir(parents=True)
    unit.write_text("[Unit]\n", encoding="utf-8")
    model = tmp_path / "mina.onnx"
    model.write_bytes(b"wake model")
    return root, model


def configure(root, model, runner, **kwargs):
    bootstrap(
        wake_word_model_source=model,
        central_host="central.tailnet",
        central_port=8765,
        central_device_id="central-stable-id",
        root=root,
        runner=runner,
        **kwargs,
    )


def test_bootstrap_verifies_authorized_tunnel_before_enabling(setup):
    root, model = setup
    runner = BootstrapRunner()
    configure(root, model, runner, audio_device_name='Jabra "SPEAK" 510')
    text = (root / "etc/mina/voice-input.env").read_text(encoding="utf-8")
    assert 'MINA_AUDIO_DEVICE_NAME="Jabra \\"SPEAK\\" 510"' in text
    assert 'MINA_CENTRAL_HOST="central.tailnet"' in text
    assert 'MINA_CENTRAL_PORT="8765"' in text
    assert 'MINA_CENTRAL_DEVICE_ID="central-stable-id"' in text
    assert 'MINA_SILENCE_SECONDS="1"' in text
    assert "WHISPER" not in text and "SOCKET" not in text
    assert (root / "opt/mina/models/mina.onnx").read_bytes() == b"wake model"
    assert runner.commands[0] == ["systemctl", "disable", "--now", "mina-voice-input.service"]
    assert runner.commands[-1] == ["systemctl", "enable", "--now", "mina-voice-input.service"]
    validation = next(command for command in runner.commands if any("SecureVoiceTransport" in part for part in command))
    assert validation[:4] == ["runuser", "-u", "mina", "--"]
    assert validation[-3:] == ["central.tailnet", "8765", "central-stable-id"]
    assert all(
        "faster-whisper" not in " ".join(command) and "snapshot_download" not in " ".join(command)
        for command in runner.commands
    )


@pytest.mark.parametrize(
    "values,match",
    [
        ({"central_host": None, "central_port": 8765, "central_device_id": "id"}, "MINA_CENTRAL_HOST"),
        ({"central_host": "central", "central_port": 0, "central_device_id": "id"}, "MINA_CENTRAL_PORT"),
        ({"central_host": "central", "central_port": 8765, "central_device_id": None}, "MINA_CENTRAL_DEVICE_ID"),
    ],
)
def test_missing_central_configuration_leaves_service_disabled(setup, values, match):
    root, model = setup
    runner = BootstrapRunner()
    with pytest.raises(BootstrapError, match=match):
        bootstrap(wake_word_model_source=model, root=root, runner=runner, **values)
    assert runner.commands == [["systemctl", "disable", "--now", "mina-voice-input.service"]]


def test_missing_model_leaves_service_disabled(setup):
    root, model = setup
    model.unlink()
    runner = BootstrapRunner()
    with pytest.raises(BootstrapError, match="wake-word model is required"):
        configure(root, model, runner)
    assert runner.commands == [["systemctl", "disable", "--now", "mina-voice-input.service"]]


def test_unauthorized_central_never_enables_service_or_overwrites_settings(setup):
    root, model = setup
    environment = root / "etc/mina/voice-input.env"
    environment.parent.mkdir(parents=True)
    environment.write_text("existing", encoding="utf-8")
    runner = BootstrapRunner(reject_central=True)
    with pytest.raises(subprocess.CalledProcessError):
        configure(root, model, runner)
    assert environment.read_text(encoding="utf-8") == "existing"
    assert not any(command[:3] == ["systemctl", "enable", "--now"] for command in runner.commands)


def test_missing_portaudio_runtime_is_installed(setup):
    root, model = setup
    runner = BootstrapRunner(portaudio_installed=False)
    configure(root, model, runner)
    assert ["apt-get", "install", "--yes", "--no-install-recommends", "libportaudio2"] in runner.commands


def test_bootstrap_can_be_repeated_without_duplicate_configuration(setup):
    root, model = setup
    runner = BootstrapRunner()
    configure(root, model, runner)
    configure(root, model, runner)
    text = (root / "etc/mina/voice-input.env").read_text(encoding="utf-8")
    assert text.count("MINA_CENTRAL_HOST=") == 1
    assert sum(command[:3] == ["systemctl", "enable", "--now"] for command in runner.commands) == 2


def test_optional_display_dependencies_and_groups_are_removed_when_disabled(setup):
    root, model = setup
    runner = BootstrapRunner()
    configure(root, model, runner, display_enabled=True, display_options={"MINA_DISPLAY_SPI_BUS": "1"})
    environment = (root / "etc/mina/voice-input.env").read_text(encoding="utf-8")
    dropin = root / "etc/systemd/system/mina-voice-input.service.d/50-mina-display.conf"
    assert 'MINA_DISPLAY_ENABLED="1"' in environment
    assert 'MINA_DISPLAY_SPI_BUS="1"' in environment
    assert dropin.read_text(encoding="utf-8") == bootstrap_voice_input._DISPLAY_DROPIN
    assert any("spidev==3.8" in command and "gpiod==2.6.0" in command for command in runner.commands)
    assert not any(command[0] == "usermod" for command in runner.commands)

    configure(root, model, runner, display_enabled=False)
    assert not dropin.exists()
    assert 'MINA_DISPLAY_ENABLED="0"' in (root / "etc/mina/voice-input.env").read_text(encoding="utf-8")


@pytest.mark.parametrize("failure", ["install", "group", "invalid"])
def test_display_configuration_failure_does_not_block_voice(setup, caplog, failure):
    root, model = setup
    configure(root, model, BootstrapRunner(), display_enabled=True)
    dropin = root / "etc/systemd/system/mina-voice-input.service.d/50-mina-display.conf"
    assert dropin.exists()
    runner = BootstrapRunner(
        fail_display_install=failure == "install",
        missing_group="gpio" if failure == "group" else None,
    )
    options = {"MINA_DISPLAY_DC": "invalid"} if failure == "invalid" else None
    configure(root, model, runner, display_enabled=True, display_options=options)
    assert not dropin.exists()
    assert runner.commands[-1] == ["systemctl", "enable", "--now", "mina-voice-input.service"]
    assert "display" in caplog.text.lower()


def test_unmanaged_display_dropin_is_not_replaced_or_deleted(setup, caplog):
    root, model = setup
    dropin = root / "etc/systemd/system/mina-voice-input.service.d/50-mina-display.conf"
    dropin.parent.mkdir()
    dropin.write_text("custom configuration", encoding="utf-8")
    runner = BootstrapRunner()
    configure(root, model, runner)
    assert dropin.read_text(encoding="utf-8") == "custom configuration"
    assert runner.commands[-1] == ["systemctl", "enable", "--now", "mina-voice-input.service"]
    assert "Unable to configure display" in caplog.text


@pytest.mark.parametrize("silence_seconds", [1, 7, 25])
def test_bootstrap_preserves_silence_duration_override(setup, silence_seconds):
    root, model = setup
    configure(root, model, BootstrapRunner(), silence_seconds=silence_seconds)
    text = (root / "etc/mina/voice-input.env").read_text(encoding="utf-8")
    assert f'MINA_SILENCE_SECONDS="{silence_seconds}"' in text


@pytest.mark.parametrize(
    "arguments,silence_env,expected",
    [([], None, 1), ([], "5", 5), (["--silence-seconds", "7"], "5", 7)],
)
def test_bootstrap_cli_defaults_and_overrides(
    monkeypatch, arguments, silence_env, expected
):
    environment = {
        "MINA_WAKE_WORD_MODEL_SOURCE": "mina.onnx",
        "MINA_CENTRAL_HOST": "central.tailnet",
        "MINA_CENTRAL_PORT": "8765",
        "MINA_CENTRAL_DEVICE_ID": "central-stable-id",
    }
    if silence_env is not None:
        environment["MINA_SILENCE_SECONDS"] = silence_env
    calls = {}
    monkeypatch.setattr(
        bootstrap_voice_input,
        "os",
        SimpleNamespace(name="posix", geteuid=lambda: 0, environ=environment),
    )
    monkeypatch.setattr(bootstrap_voice_input, "_disable_service", lambda *args: None)
    monkeypatch.setattr(bootstrap_voice_input, "_existing_settings", lambda path: {})
    monkeypatch.setattr(
        bootstrap_voice_input, "bootstrap", lambda **kwargs: calls.update(kwargs)
    )

    assert bootstrap_voice_input.main(arguments) == 0
    assert calls["silence_seconds"] == expected


def test_bootstrap_cli_preserves_and_overrides_display_settings(monkeypatch):
    previous = {
        "MINA_CENTRAL_HOST": "central.tailnet",
        "MINA_CENTRAL_PORT": "8765",
        "MINA_CENTRAL_DEVICE_ID": "central-id",
        "MINA_DISPLAY_ENABLED": "1",
        "MINA_DISPLAY_SPI_BUS": "1",
        "MINA_DISPLAY_DC": "24",
    }
    calls = {}
    monkeypatch.setattr(
        bootstrap_voice_input,
        "os",
        SimpleNamespace(name="posix", geteuid=lambda: 0, environ={}),
    )
    monkeypatch.setattr(bootstrap_voice_input, "_disable_service", lambda *args: None)
    monkeypatch.setattr(bootstrap_voice_input, "_existing_settings", lambda path: previous)
    monkeypatch.setattr(bootstrap_voice_input, "bootstrap", lambda **kwargs: calls.update(kwargs))
    assert bootstrap_voice_input.main(["--display-dc", "22"]) == 0
    assert calls["display_enabled"] is True
    assert calls["display_options"]["MINA_DISPLAY_SPI_BUS"] == "1"
    assert calls["display_options"]["MINA_DISPLAY_DC"] == "22"
    assert bootstrap_voice_input.main(["--no-display"]) == 0
    assert calls["display_enabled"] is False


def test_existing_protected_configuration_round_trips(setup, monkeypatch):
    root, model = setup
    configure(root, model, BootstrapRunner(), audio_device_name='Jabra "SPEAK" 510')
    environment = root / "etc/mina/voice-input.env"
    with environment.open("a", encoding="utf-8") as file:
        file.write('\n# Previous unrelated setting\nUNKNOWN="first"\nUNKNOWN="second"\n')
    original_stat = Path.stat

    def protected_stat(path, *args, **kwargs):
        if path == environment:
            return SimpleNamespace(st_uid=0, st_mode=0o100640)
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", protected_stat)
    monkeypatch.setattr(bootstrap_voice_input, "_reject_symlink_components", lambda *args: None)
    settings = bootstrap_voice_input._existing_settings(environment)
    assert settings["MINA_AUDIO_DEVICE_NAME"] == 'Jabra "SPEAK" 510'
    assert settings["MINA_CENTRAL_HOST"] == "central.tailnet"
    assert settings["MINA_CENTRAL_DEVICE_ID"] == "central-stable-id"
    assert "UNKNOWN" not in settings
    with environment.open("a", encoding="utf-8") as file:
        file.write('MINA_CENTRAL_HOST="another-central"\n')
    with pytest.raises(BootstrapError, match="configuration is invalid"):
        bootstrap_voice_input._existing_settings(environment)


@pytest.mark.parametrize("uid,mode", [(1, 0o100640), (0, 0o100660), (0, 0o100644)])
def test_existing_unprotected_configuration_is_rejected(setup, monkeypatch, uid, mode):
    root, model = setup
    configure(root, model, BootstrapRunner())
    environment = root / "etc/mina/voice-input.env"
    original_stat = Path.stat

    def unsafe_stat(path, *args, **kwargs):
        if path == environment:
            return SimpleNamespace(st_uid=uid, st_mode=mode)
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", unsafe_stat)
    monkeypatch.setattr(bootstrap_voice_input, "_reject_symlink_components", lambda *args: None)
    with pytest.raises(BootstrapError, match="not protected"):
        bootstrap_voice_input._existing_settings(environment)

import shutil
import subprocess
from pathlib import Path, PurePosixPath

import pytest

from scripts.bootstrap_voice_input import (
    BootstrapError,
    DEFAULT_WHISPER_MODEL_ID,
    WHISPER_FILES,
    bootstrap,
)


class BootstrapRunner:
    def __init__(
        self,
        root: Path,
        *,
        include_whisper_files: bool = True,
        portaudio_installed: bool = True,
    ) -> None:
        self.root = root
        self.commands: list[list[str]] = []
        self.options: list[dict[str, object]] = []
        self.snapshot = root / "cached-whisper"
        self.portaudio_installed = portaudio_installed
        if include_whisper_files:
            for filename in WHISPER_FILES:
                model_file = self.snapshot / filename
                model_file.parent.mkdir(parents=True, exist_ok=True)
                model_file.write_bytes(b"model")

    def __call__(self, command, **kwargs):
        command = list(command)
        self.commands.append(command)
        self.options.append(kwargs)

        if command[0] == "dpkg-query":
            installed = self.portaudio_installed
            return subprocess.CompletedProcess(
                command,
                0 if installed else 1,
                stdout="install ok installed" if installed else "",
                stderr="",
            )
        if command[0] == "install":
            destination = Path(command[-1])
            if "-d" not in command:
                shutil.copyfile(command[-2], destination)
            else:
                for directory in command[command.index("--mode") + 2 :]:
                    Path(directory).mkdir(parents=True, exist_ok=True)
        elif Path(command[0]).name == "python" and "-c" in command:
            code = command[command.index("-c") + 1]
            if "snapshot_download" in code:
                return subprocess.CompletedProcess(
                    command, 0, stdout=f"{self.snapshot}\n", stderr=""
                )
            if "OpenWakeWordDetector" in code:
                assert Path(command[-1]).is_file()

        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")


def _prepared_setup(
    tmp_path: Path, *, include_whisper_files: bool = True
) -> tuple[Path, Path, BootstrapRunner]:
    root = tmp_path / "target"
    python = root / "opt/mina/current/bin/python"
    python.parent.mkdir(parents=True)
    python.write_bytes(b"python")
    python.chmod(0o755)
    unit = root / "etc/systemd/system/mina-voice-input.service"
    unit.parent.mkdir(parents=True)
    unit.write_text("[Unit]\n", encoding="utf-8")
    source_model = tmp_path / "mina.onnx"
    source_model.write_bytes(b"wake model")
    return root, source_model, BootstrapRunner(
        root, include_whisper_files=include_whisper_files
    )


def test_bootstrap_installs_assets_configures_and_enables_service(tmp_path: Path) -> None:
    root, source_model, runner = _prepared_setup(tmp_path)

    bootstrap(
        wake_word_model_source=source_model,
        audio_device_name='Jabra "SPEAK" 510',
        root=root,
        runner=runner,
    )

    env_file = root / "etc/mina/voice-input.env"
    assert 'MINA_AUDIO_DEVICE_NAME="Jabra \\"SPEAK\\" 510"' in env_file.read_text()
    assert (
        f'MINA_WHISPER_MODEL_ID="{DEFAULT_WHISPER_MODEL_ID}"'
        in env_file.read_text()
    )
    configured_cache = str(
        root / "opt/mina/models/huggingface"
    ).replace("\\", "\\\\")
    assert (
        f'HF_HOME="{configured_cache}"' in env_file.read_text()
    )
    assert (root / "opt/mina/models/mina.onnx").read_bytes() == b"wake model"
    assert runner.commands[0] == [
        "systemctl",
        "disable",
        "--now",
        "mina-voice-input.service",
    ]
    assert runner.options[0]["check"] is False
    assert any(
        "--no-deps" in command and "openwakeword==0.6.0" in command
        for command in runner.commands
    )
    assert any(
        "faster-whisper==1.2.1" in command
        and "webrtcvad-wheels==2.0.14.post1" in command
        and "requests>=2,<3" in command
        for command in runner.commands
    )
    cache_ownership_command = [
        "chown",
        "--recursive",
        "mina:mina",
        str(root / "opt/mina/models/huggingface"),
    ]
    download_index = next(
        index
        for index, command in enumerate(runner.commands)
        if "-c" in command
        and "snapshot_download" in command[command.index("-c") + 1]
    )
    assert runner.commands.index(cache_ownership_command) > download_index
    assert runner.commands[-1] == [
        "systemctl",
        "enable",
        "--now",
        "mina-voice-input.service",
    ]


def test_bootstrap_sets_hf_home_to_configured_whisper_cache(
    tmp_path: Path,
) -> None:
    root, source_model, runner = _prepared_setup(tmp_path)
    whisper_cache = PurePosixPath("/opt/mina/models/custom-huggingface")

    bootstrap(
        wake_word_model_source=source_model,
        whisper_cache=whisper_cache,
        root=root,
        runner=runner,
    )

    env_file = root / "etc/mina/voice-input.env"
    configured_cache = str(
        root / "opt/mina/models/custom-huggingface"
    ).replace("\\", "\\\\")
    assert f'MINA_WHISPER_MODEL_CACHE="{configured_cache}"' in env_file.read_text()
    assert f'HF_HOME="{configured_cache}"' in env_file.read_text()


def test_missing_wake_word_model_leaves_service_disabled(tmp_path: Path) -> None:
    root, source_model, runner = _prepared_setup(tmp_path)
    source_model.unlink()

    with pytest.raises(BootstrapError, match="wake-word model is required"):
        bootstrap(
            wake_word_model_source=source_model,
            root=root,
            runner=runner,
        )

    assert runner.commands == [
        [
            "systemctl",
            "disable",
            "--now",
            "mina-voice-input.service",
        ]
    ]


def test_missing_whisper_files_do_not_enable_service(tmp_path: Path) -> None:
    root, source_model, runner = _prepared_setup(
        tmp_path, include_whisper_files=False
    )

    with pytest.raises(BootstrapError, match="Whisper model cache is incomplete"):
        bootstrap(
            wake_word_model_source=source_model,
            root=root,
            runner=runner,
        )

    assert not any(
        command[:3] == ["systemctl", "enable", "--now"]
        for command in runner.commands
    )


def test_missing_model_setting_leaves_service_disabled(tmp_path: Path) -> None:
    root, _, runner = _prepared_setup(tmp_path)

    with pytest.raises(BootstrapError, match="wake-word model is required"):
        bootstrap(
            wake_word_model_source=None,
            root=root,
            runner=runner,
        )

    assert runner.commands == [
        [
            "systemctl",
            "disable",
            "--now",
            "mina-voice-input.service",
        ]
    ]


def test_missing_portaudio_runtime_is_installed(tmp_path: Path) -> None:
    root, source_model, runner = _prepared_setup(tmp_path)
    runner.portaudio_installed = False

    bootstrap(
        wake_word_model_source=source_model,
        root=root,
        runner=runner,
    )

    assert [
        "apt-get",
        "install",
        "--yes",
        "--no-install-recommends",
        "libportaudio2",
    ] in runner.commands


def test_bootstrap_can_be_repeated_without_changing_provisioned_state(
    tmp_path: Path,
) -> None:
    root, source_model, runner = _prepared_setup(tmp_path)

    for _ in range(2):
        bootstrap(
            wake_word_model_source=source_model,
            root=root,
            runner=runner,
        )

    assert (root / "opt/mina/models/mina.onnx").read_bytes() == b"wake model"
    assert (
        (root / "etc/mina/voice-input.env").read_text().count(
            "MINA_WHISPER_MODEL_ID="
        )
        == 1
    )
    assert sum(
        command[:3] == ["systemctl", "enable", "--now"]
        for command in runner.commands
    ) == 2

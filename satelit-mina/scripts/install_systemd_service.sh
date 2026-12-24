#!/usr/bin/env bash
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
    printf 'Run this installer as root.\n' >&2
    exit 1
fi

cli_user="${1:-}"
if [[ "${cli_user}" != mina-deploy ]] || ! id mina-deploy >/dev/null 2>&1; then
    printf 'Usage: %s mina-deploy\n' "$0" >&2
    exit 2
fi

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "${script_dir}/.." && pwd)"
wake_word_model_source="${repo_root}/wakeword/mina.onnx"
if [[ ! -f "${wake_word_model_source}" || -L "${wake_word_model_source}" ||
    ! -s "${wake_word_model_source}" ]]; then
    printf 'Mina wake-word model is missing or invalid: %s\n' \
        "${wake_word_model_source}" >&2
    exit 1
fi

if ! getent group mina >/dev/null; then
    groupadd --system mina
fi

if ! id mina >/dev/null 2>&1; then
    useradd --system --gid mina --no-create-home --shell /usr/sbin/nologin mina
else
    usermod --gid mina mina
fi

install -d --owner root --group mina --mode 2750 \
    /opt/mina /opt/mina/versions
install -d --owner root --group mina --mode 0750 /var/log/mina
install -d --owner mina --group mina --mode 0750 /var/log/mina/output
install -d --owner root --group root --mode 0755 \
    /usr/local/lib/mina-deploy/systemd \
    /usr/local/lib/mina-deploy/scripts \
    /usr/local/lib/mina-deploy/models
if [[ ! -e /var/log/mina/service.log ]]; then
    install --owner root --group mina --mode 0660 /dev/null /var/log/mina/service.log
fi
if [[ ! -e /var/log/mina/deploy.log ]]; then
    install --owner root --group mina --mode 0640 /dev/null /var/log/mina/deploy.log
fi
install --owner root --group root --mode 0644 \
    "${repo_root}/systemd/mina.service" /etc/systemd/system/mina.service
install --owner root --group root --mode 0644 \
    "${repo_root}/systemd/mina.service" \
    /usr/local/lib/mina-deploy/systemd/mina.service
install --owner root --group root --mode 0644 \
    "${repo_root}/systemd/mina-voice-input.service" \
    /etc/systemd/system/mina-voice-input.service
install --owner root --group root --mode 0644 \
    "${repo_root}/systemd/mina-voice-input.service" \
    /usr/local/lib/mina-deploy/systemd/mina-voice-input.service
install --owner root --group root --mode 0640 \
    "${repo_root}/scripts/bootstrap_voice_input.py" \
    /usr/local/lib/mina-deploy/scripts/bootstrap_voice_input.py
install --owner root --group root --mode 0640 \
    "${wake_word_model_source}" \
    /usr/local/lib/mina-deploy/models/mina.onnx

cli_path=/usr/local/bin/mina
if [[ -e "${cli_path}" && ! -L "${cli_path}" ]]; then
    printf '%s exists and is not a symlink; refusing to replace it.\n' "${cli_path}" >&2
    exit 1
fi
if [[ -L "${cli_path}" ]] && [[ "$(readlink "${cli_path}")" != "/opt/mina/current/bin/mina" ]]; then
    printf '%s points elsewhere; refusing to replace it.\n' "${cli_path}" >&2
    exit 1
fi
ln -sfn /opt/mina/current/bin/mina "${cli_path}"

systemctl daemon-reload
systemctl enable mina.service
printf 'Mina service installed for deployment account %s.\n' "${cli_user}"

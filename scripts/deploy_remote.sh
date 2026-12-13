#!/usr/bin/env bash
set -Eeuo pipefail

version="${1:-}"
if [[ "$#" -ne 1 ]]; then
    printf 'Usage: %s <candidate-version>\n' "$0" >&2
    exit 2
fi
if [[ "${EUID}" -ne 0 ]]; then
    printf 'Run remote deployment as root.\n' >&2
    exit 1
fi
if [[ ! "${version}" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.dev[0-9]+$ ]]; then
    printf 'Invalid candidate version.\n' >&2
    exit 2
fi

if [[ ! -d /var/log/mina || -L /var/log/mina || ! -O /var/log/mina ||
    ! -f /var/log/mina/deploy.log || -L /var/log/mina/deploy.log ||
    ! -O /var/log/mina/deploy.log ]]; then
    printf 'Mina deployment logging prerequisite is missing or unsafe; run the one-time service setup.\n' >&2
    exit 1
fi
umask 027
exec >>/var/log/mina/deploy.log 2>&1
printf 'Starting Mina candidate deployment: %s\n' "${version}"

pypi_retry_helper=/usr/local/lib/mina-deploy/scripts/pypi_install_retry.py
if [[ ! -f "${pypi_retry_helper}" || -L "${pypi_retry_helper}" ||
    ! -O "${pypi_retry_helper}" ]]; then
    printf 'Mina PyPI retry helper is missing or unsafe; install/update the deployment helpers.\n'
    exit 1
fi

systemd_directory=/usr/local/lib/mina-deploy/systemd
systemd_unit_source="${systemd_directory}/mina.service"
if [[ ! -d "${systemd_directory}" || -L "${systemd_directory}" ||
    ! -O "${systemd_directory}" || ! -f "${systemd_unit_source}" ||
    -L "${systemd_unit_source}" || ! -O "${systemd_unit_source}" ]]; then
    printf 'Mina systemd unit source is missing or unsafe; run the one-time service setup/update.\n'
    exit 1
fi
voice_systemd_unit_source="${systemd_directory}/mina-voice-input.service"
if [[ ! -f "${voice_systemd_unit_source}" || -L "${voice_systemd_unit_source}" ||
    ! -O "${voice_systemd_unit_source}" ]]; then
    printf 'Mina voice-input systemd unit source is missing or unsafe; run the one-time service setup/update.\n'
    exit 1
fi
voice_bootstrap_helper=/usr/local/lib/mina-deploy/scripts/bootstrap_voice_input.py
if [[ ! -f "${voice_bootstrap_helper}" || -L "${voice_bootstrap_helper}" ||
    ! -O "${voice_bootstrap_helper}" ]]; then
    printf 'Mina voice-input bootstrap is missing or unsafe; run the one-time service setup/update.\n'
    exit 1
fi
voice_wake_word_model=/usr/local/lib/mina-deploy/models/mina.onnx
if [[ ! -f "${voice_wake_word_model}" || -L "${voice_wake_word_model}" ||
    ! -O "${voice_wake_word_model}" || ! -s "${voice_wake_word_model}" ]]; then
    printf 'Mina wake-word model is missing or unsafe; run the one-time service setup to install it from wakeword/mina.onnx.\n'
    printf 'Expected model path: %s\n' \
        "${voice_wake_word_model}"
    exit 1
fi
voice_wake_word_model_mode="$(stat -c '%a' -- "${voice_wake_word_model}")"
if [[ "${voice_wake_word_model_mode}" != 600 &&
    "${voice_wake_word_model_mode}" != 640 &&
    "${voice_wake_word_model_mode}" != 644 ]]; then
    printf 'Mina wake-word model must not be group- or world-writable: %s\n' \
        "${voice_wake_word_model}"
    exit 1
fi

if ! command -v systemctl >/dev/null 2>&1; then
    printf 'Mina deployment prerequisite is missing: systemctl.\n'
    exit 1
fi
if ! command -v python3 >/dev/null 2>&1; then
    printf 'Mina deployment prerequisite is missing: python3.\n'
    exit 1
fi
if ! id mina >/dev/null 2>&1; then
    printf 'Mina service account is missing; run the one-time service setup.\n'
    exit 1
fi
if ! getent group mina >/dev/null 2>&1; then
    printf 'Mina service group is missing; run the one-time service setup.\n'
    exit 1
fi
if ! systemctl cat mina.service >/dev/null 2>&1; then
    printf 'mina.service is missing; run the one-time service setup.\n'
    exit 1
fi

service_user="$(systemctl show --property=User --value mina.service)"
service_group="$(systemctl show --property=Group --value mina.service)"
service_directory="$(systemctl show --property=WorkingDirectory --value mina.service)"
if [[ "${service_user}" != mina || "${service_group}" != mina ||
    "${service_directory}" != /opt/mina/current ]]; then
    printf 'mina.service has unexpected User, Group, or WorkingDirectory; expected mina:mina in /opt/mina/current.\n'
    exit 1
fi

systemd_unit_target=/etc/systemd/system/mina.service
if [[ ! -f "${systemd_unit_target}" || -L "${systemd_unit_target}" ||
    ! -O "${systemd_unit_target}" ]]; then
    printf 'Installed mina.service is missing or unsafe; run the one-time service setup.\n'
    exit 1
fi
voice_systemd_unit_target=/etc/systemd/system/mina-voice-input.service
if [[ ! -f "${voice_systemd_unit_target}" || -L "${voice_systemd_unit_target}" ||
    ! -O "${voice_systemd_unit_target}" ]]; then
    printf 'Installed mina-voice-input.service is missing or unsafe; run the one-time service setup.\n'
    exit 1
fi

if [[ ! -d /opt/mina || -L /opt/mina || ! -O /opt/mina ||
    ! -d /opt/mina/versions || -L /opt/mina/versions ||
    ! -O /opt/mina/versions ]]; then
    printf 'Mina deployment directories are missing or not root-owned; run the one-time service setup.\n'
    exit 1
fi

venv_path=/opt/mina/versions/mina
current_path=/opt/mina/current
if [[ -L "${current_path}" ]]; then
    if [[ "$(readlink -- "${current_path}")" != "${venv_path}" ]]; then
        printf '/opt/mina/current points to an unexpected location; refusing deployment.\n'
        exit 1
    fi
elif [[ -e "${current_path}" ]]; then
    printf '/opt/mina/current is not a symbolic link; refusing deployment.\n'
    exit 1
fi

if [[ -L "${venv_path}" || ( -e "${venv_path}" &&
    ( ! -d "${venv_path}" || ! -O "${venv_path}" ||
    ! -x "${venv_path}/bin/python" ) ) ]]; then
    printf 'Persistent Mina virtual environment is invalid; refusing to replace it.\n'
    exit 1
fi
if [[ ! -e "${venv_path}" ]]; then
    if ! command -v python3 >/dev/null 2>&1; then
        printf 'Mina deployment prerequisite is missing: python3.\n'
        exit 1
    fi
    python3 -m venv "${venv_path}"
fi
if [[ ! -x "${venv_path}/bin/python" ]]; then
    printf 'Persistent Mina virtual environment has no executable Python interpreter.\n'
    exit 1
fi

"${venv_path}/bin/python" \
    "${pypi_retry_helper}" \
    "${version}"
pip_attempt=1
pip_max_attempts=6
pip_retry_delay=15
while true; do
    if pip_output="$("${venv_path}/bin/python" -m pip install \
        --disable-pip-version-check \
        --no-cache-dir \
        --pre \
        --index-url https://pypi.org/simple \
        "mina-voice-assistant==${version}" 2>&1)"; then
        printf '%s\n' "${pip_output}"
        break
    else
        pip_status=$?
        printf '%s\n' "${pip_output}"
    fi

    if [[ "${pip_output}" != *"No matching distribution found for mina-voice-assistant==${version}"* ]]; then
        exit "${pip_status}"
    fi
    if (( pip_attempt >= pip_max_attempts )); then
        printf 'Candidate version %s is still unavailable after %s attempts.\n' \
            "${version}" "${pip_max_attempts}"
        exit "${pip_status}"
    fi

    printf 'Candidate version %s is not visible on PyPI yet; retrying in %s seconds (attempt %s/%s).\n' \
        "${version}" "${pip_retry_delay}" "${pip_attempt}" "${pip_max_attempts}"
    sleep "${pip_retry_delay}"
    pip_attempt=$((pip_attempt + 1))
done

if [[ ! -L "${current_path}" ]]; then
    next_link="/opt/mina/current.next.$$"
    ln -s -- "${venv_path}" "${next_link}"
    mv -Tf -- "${next_link}" "${current_path}"
fi

output_log_directory=/var/log/mina/output
if [[ -L "${output_log_directory}" ||
    ( -e "${output_log_directory}" && ! -d "${output_log_directory}" ) ]]; then
    printf 'Mina output log directory is unsafe; refusing deployment.\n'
    exit 1
fi
install --directory --owner mina --group mina --mode 0750 \
    "${output_log_directory}"

systemd_unit_temp="${systemd_unit_target}.next.$$"
if [[ -e "${systemd_unit_temp}" || -L "${systemd_unit_temp}" ]]; then
    printf 'Temporary mina.service path already exists; refusing deployment.\n'
    exit 1
fi
voice_systemd_unit_temp="${voice_systemd_unit_target}.next.$$"
if [[ -e "${voice_systemd_unit_temp}" || -L "${voice_systemd_unit_temp}" ]]; then
    printf 'Temporary mina-voice-input.service path already exists; refusing deployment.\n'
    exit 1
fi
trap 'if [[ -n "${systemd_unit_temp:-}" ]]; then rm -f -- "${systemd_unit_temp}"; fi
if [[ -n "${voice_systemd_unit_temp:-}" ]]; then rm -f -- "${voice_systemd_unit_temp}"; fi' EXIT
install --owner root --group root --mode 0644 \
    "${systemd_unit_source}" "${systemd_unit_temp}"
mv -Tf -- "${systemd_unit_temp}" "${systemd_unit_target}"
systemd_unit_temp=
install --owner root --group root --mode 0644 \
    "${voice_systemd_unit_source}" "${voice_systemd_unit_temp}"
mv -Tf -- "${voice_systemd_unit_temp}" "${voice_systemd_unit_target}"
voice_systemd_unit_temp=
systemctl daemon-reload
systemctl restart mina.service
python3 "${voice_bootstrap_helper}" \
    --wake-word-model "${voice_wake_word_model}"
printf 'Candidate deployment and voice-input bootstrap completed: %s\n' "${version}"

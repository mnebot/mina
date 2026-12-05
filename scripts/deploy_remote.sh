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

if ! command -v systemctl >/dev/null 2>&1; then
    printf 'Mina deployment prerequisite is missing: systemctl.\n'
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

if [[ ! -L "${current_path}" ]]; then
    next_link="/opt/mina/current.next.$$"
    ln -s -- "${venv_path}" "${next_link}"
    mv -Tf -- "${next_link}" "${current_path}"
fi

systemctl restart mina.service
printf 'Candidate deployment completed: %s\n' "${version}"

#!/usr/bin/env bash
# planner-deploy RELEASE_ID BUCKET
# Root-owned deploy helper. Downloads an immutable release tarball from the
# releases bucket, verifies its checksum, builds a per-release venv, switches
# /opt/planner/current atomically and rolls back on a failed health check.
set -euo pipefail

if [[ $# -ne 2 ]]; then
    echo "usage: $0 RELEASE_ID BUCKET" >&2
    exit 2
fi
RELEASE_ID="$1"
BUCKET="$2"

if [[ "$(id -u)" -ne 0 ]]; then
    echo "must run as root" >&2
    exit 1
fi
if [[ ! "${RELEASE_ID}" =~ ^[0-9]{14}-[0-9a-f]{12}$ ]]; then
    echo "invalid release id '${RELEASE_ID}'" >&2
    exit 2
fi

exec 9>/run/planner-deploy.lock
if ! flock -n 9; then
    echo "another deploy is in progress" >&2
    exit 1
fi

RELEASES_DIR=/opt/planner/releases
RELEASE_DIR="${RELEASES_DIR}/${RELEASE_ID}"
CURRENT=/opt/planner/current
PREVIOUS_TARGET="$(readlink "${CURRENT}" || true)"

switch_to() {
    local target="$1"
    ln -sfn "${target}" "${CURRENT}.new.$$"
    mv -T "${CURRENT}.new.$$" "${CURRENT}"
}

rollback() {
    echo "health check failed; restoring previous release" >&2
    journalctl -u planner.service -n 50 --no-pager >&2 || true
    if [[ -n "${PREVIOUS_TARGET}" ]]; then
        switch_to "${PREVIOUS_TARGET}"
    else
        rm -f "${CURRENT}"
    fi
    systemctl restart planner.service || true
    exit 1
}

health_check() {
    local attempt
    for attempt in $(seq 1 30); do
        if curl -fsS -o /dev/null "http://127.0.0.1:8000/"; then
            return 0
        fi
        sleep 1
    done
    return 1
}

if [[ ! -f "${RELEASE_DIR}/.complete" ]]; then
    WORK="$(mktemp -d)"
    trap 'rm -rf "${WORK}"' EXIT
    aws s3 cp "s3://${BUCKET}/releases/${RELEASE_ID}/planner.tar.gz" "${WORK}/planner.tar.gz"
    aws s3 cp "s3://${BUCKET}/releases/${RELEASE_ID}/planner.tar.gz.sha256" "${WORK}/planner.tar.gz.sha256"
    (cd "${WORK}" && sha256sum -c planner.tar.gz.sha256)

    # Build in the final path: a venv embeds its absolute path and breaks if moved.
    # A directory without .complete is a failed earlier attempt and is rebuilt.
    rm -rf "${RELEASE_DIR}"
    mkdir -p "${RELEASE_DIR}"
    tar -xzf "${WORK}/planner.tar.gz" -C "${RELEASE_DIR}"
    python3.11 -m venv "${RELEASE_DIR}/.venv"
    "${RELEASE_DIR}/.venv/bin/pip" install --no-cache-dir --disable-pip-version-check -r "${RELEASE_DIR}/requirements.txt"
    "${RELEASE_DIR}/.venv/bin/pip" install --no-cache-dir --disable-pip-version-check -r "${RELEASE_DIR}/requirements-postgres.txt"
    chmod -R go-w,a+rX "${RELEASE_DIR}"
    (cd "${RELEASE_DIR}" && PLANNER_DB_PATH="$(mktemp)" .venv/bin/python -c "import app")
    test -x "${RELEASE_DIR}/.venv/bin/gunicorn"
    touch "${RELEASE_DIR}/.complete"
    rm -rf "${WORK}"
    trap - EXIT
else
    echo "release ${RELEASE_ID} already installed; switching to it"
fi

switch_to "${RELEASE_DIR}"
systemctl restart planner.service
health_check || rollback

# Prune: keep the 5 newest releases plus current/previous targets.
KEEP_CURRENT="$(readlink "${CURRENT}" || true)"
mapfile -t OLDEST_FIRST < <(ls -1dt "${RELEASES_DIR}"/*/ 2>/dev/null | tac)
KEPT=0
for dir in "${OLDEST_FIRST[@]}"; do
    dir="${dir%/}"
    [[ "${dir}" == "${KEEP_CURRENT}" || "${dir}" == "${PREVIOUS_TARGET}" ]] && continue
    TOTAL=$(ls -1d "${RELEASES_DIR}"/*/ 2>/dev/null | wc -l)
    (( TOTAL <= 5 )) && break
    rm -rf "${dir}"
done

echo "deployed ${RELEASE_ID} -> ${CURRENT}"

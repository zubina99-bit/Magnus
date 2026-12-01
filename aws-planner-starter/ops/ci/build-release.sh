#!/usr/bin/env bash
# build-release.sh [OUT_DIR]
# Builds the same release artifacts as ops/operator/publish-release.ps1:
# planner.tar.gz (app source only), host-ops.tar.gz, and <name>.sha256 files in
# "<hex>  <name>" format. Prints RELEASE_ID=<utc>-<first 12 sha256 hex>.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STARTER_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
REPO_ROOT="$(cd "${STARTER_ROOT}/.." && pwd)"
PLANNER_DIR="${REPO_ROOT}/planner"
OUT_DIR="${1:-$(mktemp -d)}"
mkdir -p "${OUT_DIR}"

WORK="$(mktemp -d)"
trap 'rm -rf "${WORK}"' EXIT
STAGE="${WORK}/src"
mkdir -p "${STAGE}"

# App source only: top-level modules, templates/, static/, requirements.txt.
# Same exclusions as publish-release.ps1 / DEPLOYMENT_CONTRACT.
find "${PLANNER_DIR}" -maxdepth 1 -name '*.py' -exec cp {} "${STAGE}/" \;
for dir in templates static; do
    [[ -d "${PLANNER_DIR}/${dir}" ]] && cp -r "${PLANNER_DIR}/${dir}" "${STAGE}/${dir}"
done
cp "${PLANNER_DIR}/requirements.txt" "${STAGE}/"
cp "${PLANNER_DIR}/requirements-postgres.txt" "${STAGE}/"
find "${STAGE}" -type d -name '__pycache__' -prune -exec rm -rf {} +

tar -czf "${OUT_DIR}/planner.tar.gz" -C "${STAGE}" .
HASH="$(sha256sum "${OUT_DIR}/planner.tar.gz" | cut -d' ' -f1)"
printf '%s  planner.tar.gz\n' "${HASH}" > "${OUT_DIR}/planner.tar.gz.sha256"
RELEASE_ID="$(date -u +%Y%m%d%H%M%S)-${HASH:0:12}"

tar -czf "${OUT_DIR}/host-ops.tar.gz" -C "${STARTER_ROOT}" \
    ops/host ops/planner.service.example ops/Caddyfile.example ops/cloudwatch-agent.json
OPS_HASH="$(sha256sum "${OUT_DIR}/host-ops.tar.gz" | cut -d' ' -f1)"
printf '%s  host-ops.tar.gz\n' "${OPS_HASH}" > "${OUT_DIR}/host-ops.tar.gz.sha256"

echo "artifacts: ${OUT_DIR}"
echo "RELEASE_ID=${RELEASE_ID}"

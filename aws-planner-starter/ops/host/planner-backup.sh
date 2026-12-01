#!/usr/bin/env bash
# planner-backup BUCKET
# Consistent online backup of every SQLite database under /var/lib/planner
# (root planner.db plus per-account and demo databases co-located there) using
# sqlite3's online backup API. Uploads a tar.gz + .sha256 to
# s3://BUCKET/backups/YYYY/MM/DD/planner-<UTC timestamp>.tar.gz.
set -euo pipefail

if [[ $# -ne 1 ]]; then
    echo "usage: $0 BUCKET" >&2
    exit 2
fi
BUCKET="$1"
REGION="${AWS_DEFAULT_REGION:-us-east-2}"
DATA_DIR=/var/lib/planner

WORK="$(mktemp -d)"
trap 'rm -rf "${WORK}"' EXIT
STAGE="${WORK}/dbs"
mkdir -p "${STAGE}"

# Copy each live database through sqlite3's backup API (consistent even while
# the app is writing), preserving paths relative to the data dir.
DATA_DIR="${DATA_DIR}" STAGE="${STAGE}" python3.11 - <<'PYEOF'
import os, sqlite3, sys
data_dir, stage = os.environ['DATA_DIR'], os.environ['STAGE']
copied = 0
for root, _dirs, files in os.walk(data_dir):
    for name in files:
        if not name.endswith('.db'):
            continue
        src = os.path.join(root, name)
        rel = os.path.relpath(src, data_dir)
        dst = os.path.join(stage, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        source = sqlite3.connect(f'file:{src}?mode=ro', uri=True)
        try:
            target = sqlite3.connect(dst)
            try:
                source.backup(target)
            finally:
                target.close()
        finally:
            source.close()
        copied += 1
if copied == 0:
    sys.exit(f'no .db files found under {data_dir}')
print(f'backed up {copied} database(s)')
PYEOF

TS="$(date -u +%Y%m%dT%H%M%SZ)"
DAY="$(date -u +%Y/%m/%d)"
NAME="planner-${TS}.tar.gz"
tar -czf "${WORK}/${NAME}" -C "${STAGE}" .
sha256sum "${WORK}/${NAME}" | sed "s|${WORK}/||" > "${WORK}/${NAME}.sha256"

aws s3 cp "${WORK}/${NAME}" "s3://${BUCKET}/backups/${DAY}/${NAME}" --region "${REGION}"
aws s3 cp "${WORK}/${NAME}.sha256" "s3://${BUCKET}/backups/${DAY}/${NAME}.sha256" --region "${REGION}"
echo "uploaded s3://${BUCKET}/backups/${DAY}/${NAME}"

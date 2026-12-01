#!/usr/bin/env bash
# planner-db-cutover.sh PGHOST PGDATABASE MASTER_SECRET_ARN BACKUPS_BUCKET
# planner-db-cutover.sh --rollback
#
# One-shot, idempotent cutover of the planner from SQLite files to the RDS
# PostgreSQL instance. Run as root via SSM (see ops/operator/db-cutover.ps1).
# Requires the EC2 role to temporarily have host_db_admin_access=true.
#
# Steps: fetch the master secret -> create/grant the planner_app IAM role ->
# stop planner.service -> S3 snapshot of the SQLite files -> run the app's
# migrate_sqlite_to_postgres.py as the planner user (IAM token auth) ->
# write /etc/planner/db.env -> start the service -> health check.
# On any failure after the stop, db.env is removed and the service is
# restarted on SQLite (the files are left untouched by the migration).

set -euo pipefail
export AWS_REGION="${AWS_REGION:-us-east-2}"
REGION="${AWS_REGION}"
DB_ENV=/etc/planner/db.env
BUNDLE=/etc/planner/rds-global-bundle.pem
VENV=/opt/planner/current/.venv
APP_DIR=/opt/planner/current

rollback() {
    rm -f "${DB_ENV}"
    systemctl restart planner.service
    curl -fsS -o /dev/null "http://127.0.0.1:8000/"
    echo "rolled back to SQLite"
}
if [[ "${1:-}" == "--rollback" ]]; then
    rollback
    exit 0
fi

if [[ $# -ne 4 ]]; then
    echo "usage: $0 PGHOST PGDATABASE MASTER_SECRET_ARN BACKUPS_BUCKET | --rollback" >&2
    exit 2
fi
PGHOST="$1"; PGDATABASE="$2"; SECRET_ARN="$3"; BACKUPS_BUCKET="$4"

fail() {
    echo "cutover failed: $*" >&2
    if systemctl is-enabled planner.service >/dev/null 2>&1; then
        rollback || true
    fi
    exit 1
}

# 1. Master credentials (temporary admin access; disable the grant afterwards).
SECRET_JSON="$(aws secretsmanager get-secret-value --secret-id "${SECRET_ARN}" \
    --query SecretString --output text --region "${REGION}")" || fail "cannot read master secret"

# 2. Create the app role and grants as the master user (verify-full TLS).
SECRET_JSON="${SECRET_JSON}" "${VENV}/bin/python" - "$PGHOST" "$PGDATABASE" <<'PY' || fail "role/grant setup failed"
import json, os, sys
import psycopg
secret, host, dbname = json.loads(os.environ.pop("SECRET_JSON")), sys.argv[1], sys.argv[2]
conn = psycopg.connect(host=host, dbname=dbname, user=secret["username"],
                       password=secret["password"], sslmode="verify-full",
                       sslrootcert="/etc/planner/rds-global-bundle.pem", autocommit=True)
conn.execute("""DO $$BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'planner_app') THEN
        CREATE ROLE planner_app LOGIN;
    END IF;
END$$""")
conn.execute("GRANT rds_iam TO planner_app")
conn.execute("GRANT CREATE ON DATABASE " + '"' + dbname + '"' + " TO planner_app")
print("planner_app role ready (LOGIN, rds_iam, CREATE on database)")
PY
unset SECRET_JSON

# 3. Snapshot the SQLite files before touching anything.
systemctl stop planner.service
/usr/local/sbin/planner-backup "${BACKUPS_BUCKET}" || fail "pre-cutover backup failed"

# 4. Run the migration as the app role (IAM token, no password).
if ! runuser -u planner -- env \
        PLANNER_DB_BACKEND=postgres \
        PLANNER_DB_PATH=/var/lib/planner/planner.db \
        PGHOST="${PGHOST}" PGDATABASE="${PGDATABASE}" PGUSER=planner_app \
        PGSSLMODE=verify-full PGSSLROOTCERT="${BUNDLE}" \
        AWS_REGION="${REGION}" \
        "${VENV}/bin/python" "${APP_DIR}/migrate_sqlite_to_postgres.py" \
            --db-path /var/lib/planner/planner.db; then
    fail "data migration failed"
fi

# 5. Point the service at PostgreSQL and start it.
umask 027
cat > "${DB_ENV}" <<EOF
PLANNER_DB_BACKEND=postgres
PGHOST=${PGHOST}
PGDATABASE=${PGDATABASE}
PGUSER=planner_app
PGSSLMODE=verify-full
PGSSLROOTCERT=${BUNDLE}
AWS_REGION=${REGION}
# libpq probes ~/.postgresql under verify-full; ProtectHome makes /home unreadable.
HOME=/var/lib/planner
EOF
chown root:planner "${DB_ENV}"
chmod 0640 "${DB_ENV}"
systemctl restart planner.service || fail "service restart failed"
healthy=0
for _ in $(seq 1 30); do
    if curl -fsS -o /dev/null "http://127.0.0.1:8000/"; then healthy=1; break; fi
    sleep 2
done
[[ "${healthy}" == 1 ]] || fail "post-cutover health check failed"
# Query the root schema with the service's own settings to prove PostgreSQL works.
runuser -u planner -- env $(grep -v '^#' "${DB_ENV}" | xargs) PLANNER_DB_PATH=/var/lib/planner/planner.db     "${VENV}/bin/python" -c "import sys; sys.path.insert(0, '${APP_DIR}'); import db; p='/var/lib/planner/planner.db'; print('accounts in postgres:', db.connect(p, p).execute('SELECT COUNT(*) FROM accounts').fetchone()[0])"     || fail "post-cutover database check failed"
echo "cutover complete: planner is now on postgresql://${PGHOST}/${PGDATABASE} as planner_app"

#!/usr/bin/env bash
# setup-host.sh NAME DATA_VOLUME_ID SITE [BACKUPS_BUCKET]
# One-time host preparation for the planner. Run as root on AL2023 via SSM.
# Idempotent: safe to re-run. SITE is either a public IPv4 (self-signed TLS) or a
# DNS hostname (automatic ACME; port 443 must be publicly reachable). When
# BACKUPS_BUCKET is given, the nightly magnus-backup.timer is enabled.
set -euo pipefail

if [[ $# -lt 3 || $# -gt 4 ]]; then
    echo "usage: $0 NAME DATA_VOLUME_ID SITE [BACKUPS_BUCKET]" >&2
    exit 2
fi
NAME="$1"
DATA_VOLUME_ID="$2"
SITE="$3"
BACKUPS_BUCKET="${4:-}"

if [[ "$(id -u)" -ne 0 ]]; then
    echo "must run as root" >&2
    exit 1
fi

CADDY_VERSION="2.11.9"
CADDY_TARBALL="caddy_${CADDY_VERSION}_linux_amd64.tar.gz"
CADDY_URL="https://github.com/caddyserver/caddy/releases/download/v${CADDY_VERSION}/${CADDY_TARBALL}"
CADDY_SHA512="0e85544340290a16ce4bfb76fe7d65e9de1bf3a6e67f5ccfff30b30d27ea4c73e078077b7bf3e58ae60b6b12e44327705287059c775bca5782e8ee85ea7edd75"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OPS_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

# --- Packages -----------------------------------------------------------------
dnf install -y python3.11 python3.11-pip amazon-cloudwatch-agent tar xfsprogs

# --- Service users ------------------------------------------------------------
groupadd -f planner
id planner >/dev/null 2>&1 || useradd --system --gid planner --no-create-home --shell /sbin/nologin planner
id caddy >/dev/null 2>&1 || useradd --system --home-dir /var/lib/caddy --no-create-home --shell /sbin/nologin caddy
install -d -m 0700 -o caddy -g caddy /var/lib/caddy
# caddy writes proxy.log into /var/log/planner, so it needs the planner group.
usermod -aG planner caddy

# --- Data volume --------------------------------------------------------------
VOL_SUFFIX="${DATA_VOLUME_ID#vol-}"
DEVICE="/dev/disk/by-id/nvme-Amazon_Elastic_Block_Store_vol${VOL_SUFFIX}"
deadline=$((SECONDS + 60))
until [[ -e "${DEVICE}" ]]; do
    if (( SECONDS >= deadline )); then
        echo "timed out waiting for data device ${DEVICE}" >&2
        exit 1
    fi
    sleep 2
done
REAL_DEVICE="$(readlink -f "${DEVICE}")"

has_partitions() {
    # More than just the whole-disk entry under lsblk means partitions exist.
    [[ $(lsblk -n -o NAME "${REAL_DEVICE}" | wc -l) -gt 1 ]]
}

if ! blkid -p "${REAL_DEVICE}" >/dev/null 2>&1 \
    && [[ -z "$(wipefs -n -o OFFSET,TYPE "${REAL_DEVICE}" 2>/dev/null | tail -n +2)" ]] \
    && ! has_partitions; then
    mkfs.xfs "${REAL_DEVICE}"
else
    echo "filesystem or signatures already present on ${REAL_DEVICE}; not formatting"
fi

UUID="$(blkid -s UUID -o value "${REAL_DEVICE}")"
mkdir -p /var/lib/planner
if ! grep -qE '^[^#]*[[:space:]]/var/lib/planner[[:space:]]' /etc/fstab; then
    printf 'UUID=%s /var/lib/planner xfs defaults,nofail 0 0\n' "${UUID}" >> /etc/fstab
fi
mountpoint -q /var/lib/planner || mount /var/lib/planner
chown planner:planner /var/lib/planner
chmod 750 /var/lib/planner

# --- Directories --------------------------------------------------------------
mkdir -p /opt/planner/releases /var/log/planner /etc/planner /etc/caddy /var/lib/caddy
chmod 755 /opt/planner /opt/planner/releases
# Caddy's ACME storage (certificates, accounts) lives under /var/lib/caddy.
chown caddy:caddy /var/lib/caddy
chmod 700 /var/lib/caddy
chown planner:planner /var/log/planner
chmod 770 /var/log/planner
touch /etc/planner/runtime.env
chown root:planner /etc/planner/runtime.env
chown root:planner /etc/planner
chmod 750 /etc/planner
chmod 640 /etc/planner/runtime.env

# --- RDS CA bundle --------------------------------------------------------------
# Pinned CA bundle for PostgreSQL sslmode=verify-full (used only when the
# optional RDS backend is switched on by planner-db-cutover).
RDS_BUNDLE_URL="https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem"
RDS_BUNDLE_SHA256="90a6f1a7978a1b1b096dca6c57511ca48d3b8cf052f8e704baf358f34ea2f21b"
curl -fsSL -o /etc/planner/rds-global-bundle.pem "${RDS_BUNDLE_URL}"
echo "${RDS_BUNDLE_SHA256}  /etc/planner/rds-global-bundle.pem" | sha256sum -c -
chown root:root /etc/planner/rds-global-bundle.pem
chmod 0644 /etc/planner/rds-global-bundle.pem

# --- Caddy --------------------------------------------------------------------
TMPDIR_CADDY="$(mktemp -d)"
trap 'rm -rf "${TMPDIR_CADDY}"' EXIT
curl -fsSL -o "${TMPDIR_CADDY}/${CADDY_TARBALL}" "${CADDY_URL}"
echo "${CADDY_SHA512}  ${TMPDIR_CADDY}/${CADDY_TARBALL}" | sha512sum -c -
tar -xzf "${TMPDIR_CADDY}/${CADDY_TARBALL}" -C "${TMPDIR_CADDY}" caddy
install -m 0755 -o root -g root "${TMPDIR_CADDY}/caddy" /usr/local/bin/caddy

if [[ "${SITE}" =~ ^[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}$ ]]; then
    SITE_ADDRESS="https://${SITE}"
    TLS_LINE='    tls internal'
    # Clients send no SNI for IP URLs and EC2 sees only its private address, so
    # tell Caddy which certificate to use; skip adding its CA to the OS trust store.
    GLOBAL_OPTIONS=$'{\n    default_sni '"${SITE}"$'\n    skip_install_trust\n}\n'
else
    SITE_ADDRESS="${SITE}"
    TLS_LINE=''
    # Hostname site: automatic ACME (TLS-ALPN-01 on port 443; port 80 stays closed).
    # Optional ACME contact email via ACME_EMAIL env var.
    GLOBAL_OPTIONS=''
    if [[ -n "${ACME_EMAIL:-}" ]]; then
        GLOBAL_OPTIONS=$'{\n    email '"${ACME_EMAIL}"$'\n}\n'
    fi
fi
{
    printf '%s' "${GLOBAL_OPTIONS}"
    sed -e "s|__SITE__|${SITE_ADDRESS}|g" -e "s|__TLS_LINE__|${TLS_LINE}|g" "${OPS_DIR}/Caddyfile.example"
    # Optional alternate hostnames that redirect to the canonical site. Caddy
    # obtains certs for them via TLS-ALPN like the main block, so their DNS must
    # already point at this host before setup runs.
    if [[ -n "${REDIRECT_HOSTS:-}" ]]; then
        REDIRECT_LIST=()
        for host in ${REDIRECT_HOSTS}; do
            if [[ ! "${host}" =~ ^([a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,}$ ]]; then
                echo "invalid REDIRECT_HOSTS entry: ${host}" >&2
                exit 1
            fi
            REDIRECT_LIST+=("${host}")
        done
        printf -v REDIRECT_NAMES '%s, ' "${REDIRECT_LIST[@]}"
        REDIRECT_NAMES="${REDIRECT_NAMES%, }"
        printf '\n%s {\n    redir https://%s{uri} permanent\n}\n' "${REDIRECT_NAMES}" "${SITE}"
    fi
} > /etc/caddy/Caddyfile
/usr/local/bin/caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
# validate runs as root and may create the proxy log; the caddy service must own it.
touch /var/log/planner/proxy.log
chown caddy:planner /var/log/planner/proxy.log
chmod 0640 /var/log/planner/proxy.log

cat > /etc/systemd/system/caddy.service <<'UNIT'
[Unit]
Description=Caddy web server (planner reverse proxy)
After=network-online.target
Wants=network-online.target

[Service]
Type=notify
User=caddy
Group=caddy
Environment=XDG_DATA_HOME=/var/lib/caddy XDG_CONFIG_HOME=/var/lib/caddy/config
ExecStart=/usr/local/bin/caddy run --environ --config /etc/caddy/Caddyfile
ExecReload=/usr/local/bin/caddy reload --config /etc/caddy/Caddyfile --force
TimeoutStopSec=5s
LimitNOFILE=1048576
AmbientCapabilities=CAP_NET_BIND_SERVICE
PrivateTmp=true
ProtectSystem=full
ReadWritePaths=/var/log/planner /var/lib/caddy
NoNewPrivileges=true
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT

# --- planner.service ----------------------------------------------------------
install -m 0644 -o root -g root "${OPS_DIR}/planner.service.example" /etc/systemd/system/planner.service
install -m 0750 -o root -g root "${SCRIPT_DIR}/planner-deploy.sh" /usr/local/sbin/planner-deploy
install -m 0750 -o root -g root "${SCRIPT_DIR}/planner-backup.sh" /usr/local/sbin/planner-backup
install -m 0750 -o root -g root "${SCRIPT_DIR}/planner-db-cutover.sh" /usr/local/sbin/planner-db-cutover

# --- Nightly backup -----------------------------------------------------------
cat > /etc/systemd/system/magnus-backup.service <<'UNIT'
[Unit]
Description=Magnus nightly SQLite backup to S3
After=network-online.target
Wants=network-online.target
RequiresMountsFor=/var/lib/planner

[Service]
Type=oneshot
User=root
EnvironmentFile=/etc/planner/backup.env
ExecStart=/usr/local/sbin/planner-backup ${BACKUPS_BUCKET}
UNIT
cat > /etc/systemd/system/magnus-backup.timer <<'UNIT'
[Unit]
Description=Nightly Magnus backup

[Timer]
OnCalendar=*-*-* 03:00:00 UTC
Persistent=true
RandomizedDelaySec=15m

[Install]
WantedBy=timers.target
UNIT
if [[ -n "${BACKUPS_BUCKET}" ]]; then
    printf 'BACKUPS_BUCKET=%s\n' "${BACKUPS_BUCKET}" > /etc/planner/backup.env
    chown root:root /etc/planner/backup.env
    chmod 0640 /etc/planner/backup.env
else
    echo "no backups bucket given; magnus-backup.timer left disabled"
fi

# --- CloudWatch agent ---------------------------------------------------------
sed "s|__PLANNER_NAME__|${NAME}|g" "${OPS_DIR}/cloudwatch-agent.json" \
    > /opt/aws/amazon-cloudwatch-agent/etc/planner.json
/opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-ctl \
    -a fetch-config -m ec2 -s -c "file:/opt/aws/amazon-cloudwatch-agent/etc/planner.json"

# --- Enable services ----------------------------------------------------------
systemctl daemon-reload
systemctl enable caddy.service
systemctl restart caddy.service
systemctl enable planner.service
if [[ -n "${BACKUPS_BUCKET}" ]]; then
    systemctl enable --now magnus-backup.timer
fi
if [[ -d /opt/planner/current ]]; then
    systemctl restart planner.service
else
    echo "no release installed yet; planner.service enabled but not started"
fi

echo "setup-host complete: name=${NAME} volume=${DATA_VOLUME_ID} site=${SITE_ADDRESS}"

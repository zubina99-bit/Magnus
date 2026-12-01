# Magnus — AWS file-only starter

No resources have been provisioned. No account is connected. These are reviewed development
foundation files, not a complete deployment and not a PostgreSQL-compatible app.
Read Work_Study_Planner_AWS_Roadmap.pdf for the research, sequencing and acceptance gates.

## What is included
- Terraform: isolated VPC, one public EC2 with no SSH ingress and closed HTTPS by default,
  encrypted persistent EBS, three private/versioned S3 buckets, SSM role, log groups and alarms.
- Optional RDS PostgreSQL: disabled until an explicit migration-ready attestation and pinned engine version.
- Separate state-bucket bootstrap with encryption, versioning, TLS-only policy and deletion prevention.
- CI unit-test/validate workflow; disabled OIDC plan workflow; trust-policy and Linux operations examples.

## What is NOT included
No AWS credentials, running app, deployment script, full CI/CD apply/deploy workflow, OIDC role
creation, IAM provisioning policy, domain, DNS, automated TLS setup, database migration,
S3 upload feature, backup job, CloudWatch agent installation, dashboard, uptime probe or HA stack.
The app role intentionally has no S3 file/backup write or database secret read permissions.
Add only scoped permissions when those features are separately implemented.

## CI and CD
The live CI/CD workflow is `.github/workflows/ci.yml` at the repository root (GitHub only runs
workflows from there): unit tests, frontend tests/build and terraform validate on every push and
pull request, plus an OIDC deploy job that runs only on pushes to `main` in the `dev` environment.
The deploy role (`<name>-github-deploy`, see infra/environments/dev/github.tf) trusts only
`repo:<owner>/<repo>:environment:dev` and may write `releases/*` and run the scoped
`<name>-deploy` SSM document on the one instance — nothing else.
Required repository variables (Settings → Environments → dev, or repo-level):
`AWS_DEPLOY_ROLE_ARN`, `AWS_REGION`, `RELEASES_BUCKET`, `INSTANCE_ID`, `DEPLOY_DOCUMENT`, `SITE_URL`.
All six come from `terraform output` after the dev apply.

Offline schema checks (provider download requires internet, not AWS credentials):
```
terraform fmt -check -recursive infra
terraform -chdir=infra/bootstrap init -backend=false
terraform -chdir=infra/bootstrap validate
terraform -chdir=infra/environments/dev init -backend=false
terraform -chdir=infra/environments/dev validate
```
These validate syntax/schema only, not availability, quota, IAM, cost or running application behavior.

## Deploy runbook — paid changes require your approval
Run from PowerShell 7 on Windows, in the `aws-planner-starter` directory. Set your AWS profile first
(`$env:AWS_PROFILE = 'your-profile'`); region defaults to us-east-2 via `$env:AWS_REGION`.

1. Install AWS CLI v2: download https://awscli.amazonaws.com/AWSCLIV2.msi, verify
   `Get-AuthenticodeSignature .\AWSCLIV2.msi` is `Valid` (Amazon Web Services signer), then
   `msiexec /i AWSCLIV2.msi /passive /norestart`. Check `"C:\Program Files\Amazon\AWSCLIV2\aws.exe" --version`.
2. Create credentials as a non-root IAM user: `aws configure sso` (recommended) or `aws configure`
   with an access key. Verify with `aws sts get-caller-identity`.
3. Fill placeholders (if a `terraform.tfvars` is missing, copy it from its `terraform.tfvars.example`; real tfvars files are gitignored). Find your IP with `curl https://checkip.amazonaws.com`:
   - `infra/bootstrap/terraform.tfvars` — `REPLACE_WITH_ACCOUNT_ID` in `state_bucket_name`
     (must be globally unique) and `REPLACE_WITH_YOUR_EMAIL` in `budget_email`.
   - `infra/environments/dev/backend.hcl` — same `REPLACE_WITH_ACCOUNT_ID` bucket name as above.
   - `infra/environments/dev/terraform.tfvars` — `https_cidrs` is `0.0.0.0/0` because the sslip.io
     hostname needs port 443 publicly reachable for Let's Encrypt (the app still requires sign-in).
     To lock the site to specific addresses instead, list CIDRs there and use an IP site (step 8).
     `alert_email` sets the CloudWatch alarm recipient — that address must click the AWS
     confirmation link once before alarm emails arrive.
4. Create the state bucket and budget (creates real charges):
   `terraform -chdir=infra/bootstrap init`; `terraform -chdir=infra/bootstrap apply`.
   Save the bootstrap state file securely. Confirm the AWS Budgets subscription email.
5. Point dev at remote state:
   `terraform -chdir=infra/environments/dev init -backend-config=backend.hcl`.
6. Create dev infrastructure: `terraform -chdir=infra/environments/dev plan`, review, then
   `terraform -chdir=infra/environments/dev apply`. This creates one EC2, an encrypted EBS data
   volume attached at /dev/sdf, three S3 buckets, an Elastic IP and log groups.
7. Publish a release: `pwsh ops/operator/publish-release.ps1` (add `-DryRun` to build locally under
   `.release/` without uploading). It prints `RELEASE_ID=<id>`.
8. Prepare the host (formats/mounts the empty data volume, installs Python 3.11, Caddy, systemd
   units, the nightly backup timer and the CloudWatch agent):
   `pwsh ops/operator/setup-host.ps1 -ReleaseId <id>` — `-Site` defaults to the `site_hostname`
   output (`<ip-with-dashes>.sslip.io`), which gets a real Let's Encrypt certificate via
   TLS-ALPN-01 on port 443. Passing a bare IP instead produces a self-signed cert (`tls internal`).
   `-AcmeEmail` sets the ACME contact address.
9. Deploy: `pwsh ops/operator/deploy.ps1 -ReleaseId <id>`. The on-host helper verifies the sha256,
   builds a venv, switches `/opt/planner/current` atomically, health-checks `GET /` and rolls back
   on failure; the script then checks `https://<site_hostname>/magnus`.
10. Smoke test: browse the `site_url` output (`https://<ip-with-dashes>.sslip.io/`) — a real
    certificate, no warning. Register a fictional account, sign in, create a task, refresh/restart
    and verify readback, reminder behavior, timezone handling and sign-out. Test account isolation.
11. If you restricted `https_cidrs` to your own IP and it changes, update it in
    `infra/environments/dev/terraform.tfvars` and re-run step 6 before the site becomes unreachable.

An instance replacement must reattach the retained data volume in the same AZ; setup-host.sh never
formats a disk that has an existing filesystem or signatures.

## Nightly backups and restore
`magnus-backup.timer` runs `planner-backup` daily at 03:00 UTC (±15 min jitter). It makes a
consistent online copy of every `*.db` under `/var/lib/planner` (root `planner.db`, per-account
dbs in `planner.db.accounts/` and demo dbs) through sqlite3's backup API, then uploads
`backups/YYYY/MM/DD/planner-<UTCts>.tar.gz` plus `.sha256` to the backups bucket. Logs are in the
journal (`journalctl -u magnus-backup`).

Restore, on the host via SSM:
1. `aws s3 cp s3://<backups bucket>/backups/<YYYY>/<MM>/<DD>/planner-<ts>.tar.gz .` plus `.sha256`,
   then `sha256sum -c planner-<ts>.tar.gz.sha256`.
2. `systemctl stop planner.service`.
3. Extract to a staging dir and copy the `.db` files back over `/var/lib/planner`, preserving
   relative paths (`planner.db`, `planner.db.accounts/<uuid>.db`, ...), owner `planner:planner`.
4. `systemctl start planner.service` and sign in to verify tasks and reminders.

## Running Terraform through WSL
If Windows `terraform` hangs at "waiting for plugin to start", run it from WSL Ubuntu with Linux Terraform
installed at `~/bin/terraform`, e.g. `wsl -d Ubuntu -- bash ops/operator/tf-wsl.sh dev plan "-out=dev.tfplan"`.
After a dev apply, save outputs for the operator scripts:
`wsl -d Ubuntu -- bash ops/operator/tf-wsl.sh dev output -json | Out-File -Encoding utf8 infra/environments/dev/outputs.json`.
The deployed dev stack uses us-east-2 because the account's organization policy denies EC2/SSM in us-east-1.

## Safety and billing
Applying creates real charges. RDS, EBS, public IPv4, log ingestion and S3 storage are not universally
free; backups/snapshots continue billing after compute stops. Set a Budget first. No destroy workflow.
Deletion protection and prevent_destroy require deliberate operator changes for cleanup; final snapshot
names must be unique per later deletion. Do not remove protections casually or store state in Git.
No autoscaling/resource-creation loop is supplied. The fixed count is one EC2 and zero or one RDS.

## SQLite and RDS are not interchangeable
Keep the full root database plus account/demo directories. RDS migration needs PostgreSQL schemas,
account-scoped rows, replacement of SQLite-only queries, transaction tests and a rehearsed cutover.
RDS does not support SQLite. S3 must never hold a live SQLite database.
Keep Lovable Cloud untouched unless a separate migration is explicitly authorized.

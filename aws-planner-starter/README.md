# Work & Study Planner — AWS file-only starter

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

## Use after approval, not now
Copy infra/, ops/ and .github/workflows/ci.yml into the repository containing planner/.
Do not replace existing workflows without merging their checks. The examples do not run automatically.
Before enabling workflows, pin all actions to reviewed full commit SHAs, and refresh Terraform and
provider patch versions. Commit the generated .terraform.lock.hcl for each root; omit .terraform/.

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
   - `infra/environments/dev/terraform.tfvars` — `https_cidrs` holds the operator's current home IP;
     update it if your ISP changes it. `alert_email` stays commented until you have a real address.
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
   units and the CloudWatch agent):
   `pwsh ops/operator/setup-host.ps1 -ReleaseId <id>` — `-Site` defaults to the instance's Elastic
   IP. An IP site gets a self-signed cert (`tls internal`); pass a DNS name instead for automatic
   ACME, which requires port 443 reachable publicly (not locked to one CIDR).
9. Deploy: `pwsh ops/operator/deploy.ps1 -ReleaseId <id>`. The on-host helper verifies the sha256,
   builds a venv, switches `/opt/planner/current` atomically, health-checks `GET /` and rolls back
   on failure.
10. Smoke test: browse `https://<public_ipv4>/` — a certificate warning is expected for the
    self-signed IP site. Register a fictional account, sign in, create a task, refresh/restart and
    verify readback, reminder behavior, timezone handling and sign-out. Test account isolation.
11. When your home IP changes, update `https_cidrs` in `infra/environments/dev/terraform.tfvars`
    and re-run step 6 before the site becomes unreachable.

An instance replacement must reattach the retained data volume in the same AZ; setup-host.sh never
formats a disk that has an existing filesystem or signatures.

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

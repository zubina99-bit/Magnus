# Contract for a later reviewed CD implementation (not executable)

1. Protected main branch; required CI. Production environment restricts branches and uses a reviewer
   when available on the GitHub plan. Fallback: authorized manual approval outside Actions.
2. Release job builds only planner source/templates/static + locked dependencies. Never include
   *.db, *.db.accounts/, *.demos/, .env, .git, node_modules or credentials.
3. Publish an immutable release key releases/<full-commit-sha>/planner.tar.gz and SHA-256 checksum.
   Deploy by exact SHA, not latest. CI has PutObject only in that prefix, not application-data access.
4. Use short-lived GitHub OIDC. Separate plan, apply and deploy roles; exact repo+environment subject
   plus sts.amazonaws.com audience. If the organization customizes subjects, use the real configured sub.
5. Deploy via SSM to one tagged EC2 using a reviewed, narrowly permitted custom SSM document.
   Do not permit unrestricted AWS-RunShellScript from an untrusted workflow; remote execution is root-powerful.
6. Root-owned deploy helper serializes operations, verifies immutable artifacts/checksums, downloads
   to /opt/planner/releases/<sha>, installs a per-release venv, never overwrites /var/lib/planner,
   validates imports, switches /opt/planner/current atomically and restarts planner.service.
7. On health-check failure, restore previous symlink/service. Stop after one failed deploy, alert and
   investigate. A schema migration requires backward compatibility and a distinct backup/rollback plan.
8. Same-origin HTTPS test: register a fictional account, verify sign-in, create task, refresh/restart,
   verify readback, reminder behavior, timezone handling and sign-out. Also test account isolation.
9. SQLite deploy may have a short maintenance window. Never claim zero downtime with one host.
   Add a small /healthz endpoint in a later application change; current GET / only proves HTTP liveness.
10. Infra changes: trusted plan -> approval of exact plan/commit -> serialized apply -> verification.
    Protect plan artifacts as sensitive; short retention and no public PR upload. Deploy role cannot
    create EC2/RDS or read state. Plan role lock writes are scoped to the state .tflock object.

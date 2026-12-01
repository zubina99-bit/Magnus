#!/usr/bin/env bash
# Run Linux Terraform from WSL against this repo's roots, using the Windows AWS profile.
# Windows Terraform can stall on provider start-up on some machines; this avoids that.
# usage (PowerShell): wsl -d Ubuntu -- bash ops/operator/tf-wsl.sh <bootstrap|dev> <terraform args...>
set -euo pipefail
ROOT="$1"; shift
BASE="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../infra" && pwd)"
case "$ROOT" in bootstrap) DIR="$BASE/bootstrap" ;; dev) DIR="$BASE/environments/dev" ;; *) echo "usage: $0 <bootstrap|dev> args..." >&2; exit 2 ;; esac
WINHOME="${WINHOME:-/mnt/c/Users/$(cmd.exe /c 'echo %USERNAME%' 2>/dev/null | tr -d '\r')}"
export AWS_SHARED_CREDENTIALS_FILE="$WINHOME/.aws/credentials" AWS_CONFIG_FILE="$WINHOME/.aws/config"
export AWS_PROFILE="${AWS_PROFILE:-magnus}" TF_DATA_DIR="$HOME/tfdata/$ROOT" TF_IN_AUTOMATION=1
cd "$DIR"
exec "${TERRAFORM:-$HOME/bin/terraform}" "$@"

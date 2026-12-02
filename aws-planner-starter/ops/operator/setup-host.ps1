# setup-host.ps1 -ReleaseId <id> [-Site <ip-or-domain>]
# Runs ops/host/setup-host.sh on the dev instance via SSM AWS-RunShellScript.
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$ReleaseId,
    [string]$Site,
    # Optional ACME (Let's Encrypt) contact email for hostname sites.
    [string]$AcmeEmail = ''
)
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'; [Console]::OutputEncoding = [Text.Encoding]::UTF8

$StarterRoot = Resolve-Path (Join-Path $PSScriptRoot '..\..')
$DevRoot = Join-Path $StarterRoot 'infra\environments\dev'
$Region = $env:AWS_REGION; if (-not $Region) { $Region = 'us-east-2' }

$outputs = $(if (Test-Path (Join-Path $DevRoot "outputs.json")) { Get-Content -Raw (Join-Path $DevRoot "outputs.json") } else { terraform "-chdir=$DevRoot" output -json }) | ConvertFrom-Json
if (-not $outputs) { throw "Could not read terraform outputs from $DevRoot" }
$InstanceId = $outputs.instance_id.value
$Bucket = $outputs.storage_buckets.value.releases
$BackupsBucket = $outputs.storage_buckets.value.backups
$VolumeId = $outputs.data_volume_id.value
if (-not $Site) { $Site = $outputs.site_hostname.value }
$RedirectHosts = @($outputs.site_redirect_hosts.value) -join ' '
$Name = (Get-Content (Join-Path $DevRoot 'terraform.tfvars') | Select-String '^name\s*=\s*"([^"]+)"').Matches.Groups[1].Value
foreach ($v in 'InstanceId', 'Bucket', 'VolumeId', 'Site', 'Name') {
    if (-not (Get-Variable $v -ValueOnly)) { throw "missing value for $v" }
}

$commands = @(
    'set -euo pipefail',
    "export AWS_DEFAULT_REGION=$Region",
    "export ACME_EMAIL='$AcmeEmail'",
    "export REDIRECT_HOSTS='$RedirectHosts'",
    'TMP=$(mktemp -d); cd "$TMP"',
    "aws s3 cp s3://$Bucket/releases/$ReleaseId/host-ops.tar.gz host-ops.tar.gz",
    "aws s3 cp s3://$Bucket/releases/$ReleaseId/host-ops.tar.gz.sha256 host-ops.tar.gz.sha256",
    'sha256sum -c host-ops.tar.gz.sha256',
    'tar -xzf host-ops.tar.gz',
    "bash ops/host/setup-host.sh '$Name' '$VolumeId' '$Site' '$BackupsBucket'"
)
$params = @{
    DocumentName   = 'AWS-RunShellScript'
    InstanceIds    = @($InstanceId)
    Parameters     = @{ commands = $commands }
    TimeoutSeconds = 1800
}
$paramsFile = Join-Path ([IO.Path]::GetTempPath()) ("ssm-params-" + [guid]::NewGuid().ToString('N') + '.json')
$json = $params | ConvertTo-Json -Depth 6 -Compress
[IO.File]::WriteAllText($paramsFile, $json)

Write-Host "sending SSM command to $InstanceId (site=$Site, release=$ReleaseId)..."
$commandId = aws ssm send-command --cli-input-json "file://$paramsFile" --region $Region --query 'Command.CommandId' --output text
if ($LASTEXITCODE -ne 0) { throw "aws ssm send-command failed" }
Write-Host "command id: $commandId; waiting for completion..."

$status = ''
while ($true) {
    $status = aws ssm get-command-invocation --command-id $commandId --instance-id $InstanceId --region $Region --query 'Status' --output text 2>$null
    if ($status -in 'Success', 'Failed', 'Cancelled', 'TimedOut') { break }
    Start-Sleep -Seconds 5
}
$inv = aws ssm get-command-invocation --command-id $commandId --instance-id $InstanceId --region $Region | ConvertFrom-Json
Write-Host "`n--- stdout ---`n$($inv.StandardOutputContent)"
Write-Host "`n--- stderr ---`n$($inv.StandardErrorContent)"
Write-Host "status: $status  exit code: $($inv.ResponseCode)"
if ($status -ne 'Success' -or $inv.ResponseCode -ne 0) { exit 1 }

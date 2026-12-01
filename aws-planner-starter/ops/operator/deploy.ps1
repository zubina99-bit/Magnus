# deploy.ps1 -ReleaseId <id>
# Runs /usr/local/sbin/planner-deploy on the dev instance via SSM
# AWS-RunShellScript and prints the result plus the site URL.
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$ReleaseId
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
$SiteUrl = $outputs.site_url.value
foreach ($v in 'InstanceId', 'Bucket', 'SiteUrl') {
    if (-not (Get-Variable $v -ValueOnly)) { throw "missing value for $v" }
}

$commands = @(
    'set -euo pipefail',
    "export AWS_DEFAULT_REGION=$Region",
    "/usr/local/sbin/planner-deploy '$ReleaseId' '$Bucket'"
)
$params = @{
    DocumentName   = 'AWS-RunShellScript'
    InstanceIds    = @($InstanceId)
    Parameters     = @{ commands = $commands }
    TimeoutSeconds = 1200
}
$paramsFile = Join-Path ([IO.Path]::GetTempPath()) ("ssm-params-" + [guid]::NewGuid().ToString('N') + '.json')
$json = $params | ConvertTo-Json -Depth 6 -Compress
[IO.File]::WriteAllText($paramsFile, $json)

Write-Host "deploying release $ReleaseId on $InstanceId..."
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
try {
    $health = Invoke-WebRequest -Uri "$SiteUrl/magnus" -UseBasicParsing -TimeoutSec 30 -MaximumRedirection 5
    Write-Host "health check $SiteUrl/magnus -> $($health.StatusCode)"
} catch {
    Write-Host "health check $SiteUrl/magnus failed: $($_.Exception.Message)"
    exit 1
}
Write-Host "`nsite: $SiteUrl/"

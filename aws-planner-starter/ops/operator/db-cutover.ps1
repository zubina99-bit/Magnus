# db-cutover.ps1 [-Rollback]
# Runs ops/host/planner-db-cutover.sh on the dev instance via SSM AWS-RunShellScript.
# Requires enable_rds applied and host_db_admin_access=true for the cutover run
# (turn it back off afterwards). --rollback returns the service to SQLite.
[CmdletBinding()]
param(
    [switch]$Rollback
)
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'; [Console]::OutputEncoding = [Text.Encoding]::UTF8

$StarterRoot = Resolve-Path (Join-Path $PSScriptRoot '..\..')
$DevRoot = Join-Path $StarterRoot 'infra\environments\dev'
$Region = $env:AWS_REGION; if (-not $Region) { $Region = 'us-east-2' }

$outputs = $(if (Test-Path (Join-Path $DevRoot "outputs.json")) { Get-Content -Raw (Join-Path $DevRoot "outputs.json") } else { terraform "-chdir=$DevRoot" output -json }) | ConvertFrom-Json
if (-not $outputs) { throw "Could not read terraform outputs from $DevRoot" }
$InstanceId = $outputs.instance_id.value
$RdsEndpoint = $outputs.rds_endpoint.value
$RdsDbName = $outputs.rds_db_name.value
$RdsSecretArn = $outputs.rds_admin_secret_arn.value
$BackupsBucket = $outputs.storage_buckets.value.backups

$commands = @('set -euo pipefail', "export AWS_DEFAULT_REGION=$Region")
if ($Rollback) {
    $commands += '/usr/local/sbin/planner-db-cutover --rollback'
}
else {
    foreach ($v in 'RdsEndpoint', 'RdsDbName', 'RdsSecretArn', 'BackupsBucket') {
        if (-not (Get-Variable $v -ValueOnly)) { throw "missing terraform output for $v (is enable_rds applied?)" }
    }
    $commands += "/usr/local/sbin/planner-db-cutover '$RdsEndpoint' '$RdsDbName' '$RdsSecretArn' '$BackupsBucket'"
}
$params = @{
    DocumentName   = 'AWS-RunShellScript'
    InstanceIds    = @($InstanceId)
    Parameters     = @{ commands = $commands }
    TimeoutSeconds = 1800
}
$paramsFile = Join-Path ([IO.Path]::GetTempPath()) ("ssm-params-" + [guid]::NewGuid().ToString('N') + '.json')
$json = $params | ConvertTo-Json -Depth 6 -Compress
[IO.File]::WriteAllText($paramsFile, $json)

Write-Host "sending SSM command to $InstanceId (rollback=$Rollback)..."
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

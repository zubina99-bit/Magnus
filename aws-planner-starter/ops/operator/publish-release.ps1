# publish-release.ps1 [-DryRun]
# Builds planner.tar.gz + host-ops.tar.gz with sha256 files and uploads all four
# to s3://<releases bucket>/releases/<id>/. Requires AWS credentials in the
# environment (AWS_PROFILE / SSO session) for a real publish.
[CmdletBinding()]
param(
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'; [Console]::OutputEncoding = [Text.Encoding]::UTF8

$StarterRoot = Resolve-Path (Join-Path $PSScriptRoot '..\..')
$PlannerDir = Resolve-Path (Join-Path $StarterRoot '..\planner')
$DevRoot = Join-Path $StarterRoot 'infra\environments\dev'

# --- Terraform outputs (releases bucket; only needed for a real publish) ------
$Region = $env:AWS_REGION; if (-not $Region) { $Region = 'us-east-2' }
$ReleasesBucket = $null
if (-not $DryRun) {
    $outputs = $(if (Test-Path (Join-Path $DevRoot "outputs.json")) { Get-Content -Raw (Join-Path $DevRoot "outputs.json") } else { terraform "-chdir=$DevRoot" output -json }) | ConvertFrom-Json
    if (-not $outputs) { throw "Could not read terraform outputs from $DevRoot" }
    $ReleasesBucket = $outputs.storage_buckets.value.releases
    if (-not $ReleasesBucket) { throw "terraform output storage_buckets.releases is empty" }
}

function New-Sha256File([string]$Path, [string]$BaseName, [string]$OutFile) {
    $hex = (Get-FileHash -Algorithm SHA256 $Path).Hash.ToLower()
    [IO.File]::WriteAllText($OutFile, "$hex  $BaseName`n")
    return $hex
}

# --- Stage planner release ----------------------------------------------------
$work = Join-Path ([IO.Path]::GetTempPath()) ("planner-release-" + [guid]::NewGuid().ToString('N'))
$stage = Join-Path $work 'src'
New-Item -ItemType Directory -Path $stage | Out-Null
try {
    # App source only: top-level modules, templates/, static/, requirements.txt.
    # Excludes per DEPLOYMENT_CONTRACT: *.db, *.db.accounts/, *.demos/, .env,
    # .git, node_modules, .venv, __pycache__, credentials, tests/, *.md.
    $pyModules = Get-ChildItem -Path $PlannerDir -Filter '*.py' -File |
        Where-Object { $_.DirectoryName -eq $PlannerDir.Path }
    foreach ($f in $pyModules) { Copy-Item $f.FullName $stage }
    foreach ($dir in 'templates', 'static') {
        $src = Join-Path $PlannerDir $dir
        if (Test-Path $src) { Copy-Item $src (Join-Path $stage $dir) -Recurse }
    }
    Copy-Item (Join-Path $PlannerDir 'requirements.txt') $stage
    Copy-Item (Join-Path $PlannerDir 'requirements-postgres.txt') $stage
    # Drop caches that may have been copied inside static/templates.
    Get-ChildItem $stage -Recurse -Directory -Filter '__pycache__' |
        Remove-Item -Recurse -Force

    $tarball = Join-Path $work 'planner.tar.gz'
    & "C:\Windows\System32\tar.exe" -czf $tarball -C $stage .
    if ($LASTEXITCODE -ne 0) { throw "tar failed for planner.tar.gz" }

    $hash = New-Sha256File $tarball 'planner.tar.gz' (Join-Path $work 'planner.tar.gz.sha256')
    $ReleaseId = (Get-Date).ToUniversalTime().ToString('yyyyMMddHHmmss') + '-' + $hash.Substring(0, 12)

    # --- host-ops tarball -----------------------------------------------------
    $opsFiles = @('ops\host', 'ops\planner.service.example', 'ops\Caddyfile.example', 'ops\cloudwatch-agent.json')
    $opsTarball = Join-Path $work 'host-ops.tar.gz'
    & "C:\Windows\System32\tar.exe" -czf $opsTarball -C $StarterRoot @opsFiles
    if ($LASTEXITCODE -ne 0) { throw "tar failed for host-ops.tar.gz" }
    New-Sha256File $opsTarball 'host-ops.tar.gz' (Join-Path $work 'host-ops.tar.gz.sha256') | Out-Null

    Write-Host "release id: $ReleaseId"
    Write-Host "`nplanner.tar.gz contents:"
    & "C:\Windows\System32\tar.exe" -tzf $tarball | ForEach-Object { Write-Host "  $_" }
    Write-Host "`nhost-ops.tar.gz contents:"
    & "C:\Windows\System32\tar.exe" -tzf $opsTarball | ForEach-Object { Write-Host "  $_" }

    if ($DryRun) {
        $outDir = Join-Path $StarterRoot ".release\$ReleaseId"
        New-Item -ItemType Directory -Path $outDir -Force | Out-Null
        foreach ($n in 'planner.tar.gz', 'planner.tar.gz.sha256', 'host-ops.tar.gz', 'host-ops.tar.gz.sha256') {
            Copy-Item (Join-Path $work $n) $outDir
        }
        Write-Host "`nDryRun: artifacts written to $outDir (nothing uploaded)"
        Write-Host "sha256 files:"
        Get-Content (Join-Path $outDir 'planner.tar.gz.sha256') | ForEach-Object { Write-Host "  $_" }
        Get-Content (Join-Path $outDir 'host-ops.tar.gz.sha256') | ForEach-Object { Write-Host "  $_" }
        return
    }

    # --- Upload (immutable: refuse if key already exists) ---------------------
    $prefix = "releases/$ReleaseId"
    $existing = aws s3api head-object --bucket $ReleasesBucket --key "$prefix/planner.tar.gz" --region $Region 2>$null
    if ($LASTEXITCODE -eq 0) { throw "s3://$ReleasesBucket/$prefix/planner.tar.gz already exists; releases are immutable" }
    foreach ($n in 'planner.tar.gz', 'planner.tar.gz.sha256', 'host-ops.tar.gz', 'host-ops.tar.gz.sha256') {
        aws s3 cp (Join-Path $work $n) "s3://$ReleasesBucket/$prefix/$n" --region $Region
        if ($LASTEXITCODE -ne 0) { throw "upload failed for $n" }
    }
    Write-Host "`npublished to s3://$ReleasesBucket/$prefix/"
    Write-Host "RELEASE_ID=$ReleaseId"
}
finally {
    Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue
}

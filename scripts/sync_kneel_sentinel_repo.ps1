param(
    [string]$WsRoot = (Join-Path $HOME "Downloads\kneel130_renode_ws"),
    [string]$MirrorRoot = "",
    [string]$HtmlPath = "",
    [switch]$SkipZip
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($MirrorRoot)) {
    $driveCandidates = @("G:\My Drive", "H:\My Drive", (Join-Path $HOME "Google Drive\My Drive"))
    $foundDrive = $driveCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($foundDrive) {
        $MirrorRoot = Join-Path $foundDrive "KNEEL_SENTINEL_REPO"
    } else {
        $MirrorRoot = Join-Path $HOME "Documents\KNEEL_SENTINEL_REPO"
    }
}

$stamp = Get-Date -Format "yyyy-MM-dd_HHmm"
$dirs = @(
    $MirrorRoot,
    (Join-Path $MirrorRoot "kneel130\silicon_src"),
    (Join-Path $MirrorRoot "kneel130\workflows"),
    (Join-Path $MirrorRoot "kneel130\scripts"),
    (Join-Path $MirrorRoot "kneel130\em_archives"),
    (Join-Path $MirrorRoot "kneel130\docs"),
    (Join-Path $MirrorRoot "sentinel_ik\dashboard"),
    (Join-Path $MirrorRoot "sentinel_ik\notebooks"),
    (Join-Path $MirrorRoot "sentinel_ik\exports"),
    (Join-Path $MirrorRoot "snapshots")
)
foreach ($d in $dirs) { New-Item -ItemType Directory -Force -Path $d | Out-Null }

Write-Host "[REPO] Source WS : $WsRoot" -ForegroundColor Cyan
Write-Host "[REPO] Target Dir: $MirrorRoot" -ForegroundColor Cyan

function Copy-TreeSafe {
    param([string]$Src, [string]$Dst)
    if (-not (Test-Path $Src)) { return 0 }
    New-Item -ItemType Directory -Force -Path $Dst | Out-Null
    $count = 0
    Get-ChildItem -Path $Src -Recurse -File -ErrorAction SilentlyContinue |
        Where-Object {
            $_.FullName -notmatch '\\\.git\\' -and
            $_.FullName -notmatch '\\__pycache__\\' -and
            $_.FullName -notmatch '\\node_modules\\'
        } | ForEach-Object {
            $rel = $_.FullName.Substring($Src.Length).TrimStart('\')
            $target = Join-Path $Dst $rel
            $tdir = Split-Path -Parent $target
            if (-not (Test-Path $tdir)) { New-Item -ItemType Directory -Force -Path $tdir | Out-Null }
            Copy-Item -LiteralPath $_.FullName -Destination $target -Force
            $count++
        }
    return $count
}

$total = 0
$total += Copy-TreeSafe (Join-Path $WsRoot "silicon") (Join-Path $MirrorRoot "kneel130\silicon_src")
$total += Copy-TreeSafe (Join-Path $WsRoot ".github\workflows") (Join-Path $MirrorRoot "kneel130\workflows")
$total += Copy-TreeSafe (Join-Path $WsRoot "scripts") (Join-Path $MirrorRoot "kneel130\scripts")
$total += Copy-TreeSafe (Join-Path $WsRoot "docs") (Join-Path $MirrorRoot "kneel130\docs")

foreach ($doc in @("kneel130_readiness_scorecard.md", "kneel130_assumption_correlation_matrix.md", "KNEEL_SENTINEL_MASTER_INDEX.md")) {
    $dp = Join-Path $WsRoot $doc
    if (Test-Path $dp) {
        Copy-Item -LiteralPath $dp -Destination (Join-Path $MirrorRoot ("kneel130\docs\" + $doc)) -Force
        $total++
    }
}

Get-ChildItem -Path $WsRoot -Directory -Filter "em_archive_r*" -ErrorAction SilentlyContinue | ForEach-Object {
    $c = Copy-TreeSafe $_.FullName (Join-Path $MirrorRoot ("kneel130\em_archives\" + $_.Name))
    Write-Host "  + $($_.Name): $c files" -ForegroundColor Green
    $total += $c
}

if ([string]::IsNullOrWhiteSpace($HtmlPath)) {
    $cands = @(
        (Join-Path $WsRoot "dashboard\autonomous_physiological_crawler_simulation.html"),
        (Join-Path $WsRoot "autonomous_physiological_crawler_simulation.html"),
        (Join-Path $HOME "Downloads\autonomous_physiological_crawler_simulation.html")
    )
    $HtmlPath = $cands | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if ($HtmlPath -and (Test-Path $HtmlPath)) {
    Copy-Item -LiteralPath $HtmlPath -Destination (Join-Path $MirrorRoot "sentinel_ik\dashboard\autonomous_physiological_crawler_simulation.html") -Force
    Copy-Item -LiteralPath $HtmlPath -Destination (Join-Path $MirrorRoot ("sentinel_ik\exports\sentinel_ik_" + $stamp + ".html")) -Force
    Write-Host "  + HTML dashboard synced: $HtmlPath" -ForegroundColor Green
    $total++
} else {
    Write-Host "  ! HTML dashboard not found locally (pass -HtmlPath)." -ForegroundColor Yellow
}

Get-ChildItem -Path (Join-Path $HOME "Downloads") -File -Filter "*.ipynb" -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -match "SENTINEL|MedGemma|KNEEL" } | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $MirrorRoot ("sentinel_ik\notebooks\" + $_.Name)) -Force
        Write-Host "  + Notebook mirrored: $($_.Name)" -ForegroundColor Green
        $total++
    }

$gitMeta = Join-Path $MirrorRoot "kneel130\docs\git_status_snapshot.txt"
Push-Location $WsRoot
try {
    $logOut = git log -n 10 --oneline --decorate 2>&1
    $stOut = git status -s 2>&1
    @("Snapshot: $stamp", "", "=== GIT LOG ===", $logOut, "", "=== GIT STATUS ===", $stOut) |
        Set-Content -Path $gitMeta -Encoding UTF8
} catch {
    "git metadata unavailable: $($_.Exception.Message)" | Set-Content -Path $gitMeta -Encoding UTF8
} finally {
    Pop-Location
}

$manifestPath = Join-Path $MirrorRoot "manifest_sha256.csv"
$rows = Get-ChildItem -Path $MirrorRoot -Recurse -File |
    Where-Object { $_.FullName -notmatch '\\snapshots\\' -and $_.FullName -ne $manifestPath } |
    Sort-Object FullName |
    ForEach-Object {
        $rel = $_.FullName.Substring($MirrorRoot.Length).TrimStart('\')
        $hash = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash
        [PSCustomObject]@{
            RelativePath     = $rel
            SizeBytes        = $_.Length
            LastWriteTimeUtc = $_.LastWriteTimeUtc.ToString("o")
            SHA256           = $hash
        }
    }
$rows | Export-Csv -Path $manifestPath -NoTypeInformation -Encoding UTF8

Write-Host "[OK] Mirrored $total files. SHA-256 manifest: $manifestPath" -ForegroundColor Green

if (-not $SkipZip) {
    $zipOut = Join-Path $MirrorRoot ("snapshots\KNEEL_SENTINEL_BACKUP_" + $stamp + ".zip")
    $items = @("kneel130", "sentinel_ik", "manifest_sha256.csv") |
        ForEach-Object { Join-Path $MirrorRoot $_ } |
        Where-Object { Test-Path $_ }
    Compress-Archive -Path $items -DestinationPath $zipOut -Force
    Write-Host "[OK] Portable backup zip: $zipOut" -ForegroundColor Cyan
}

Write-Host "[DONE] Upload snapshots\ zip to Google Drive if Drive for Desktop is not mounted." -ForegroundColor Yellow

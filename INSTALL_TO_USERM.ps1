param(
  [Parameter(Mandatory=$true)][string]$Repo
)
$ErrorActionPreference = 'Stop'
$Source = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not (Test-Path (Join-Path $Repo '.git'))) {
  throw "Target must be a Git clone, not an extracted directory: $Repo. Read INSTALL_SP500.md."
}
$changes = & git -C $Repo status --porcelain
if ($LASTEXITCODE -ne 0) { throw "Cannot inspect Git repository" }
if ($changes) {
  throw "There are existing uncommitted changes in your Git clone. Commit/stash them before installing to avoid losing work."
}
& git -C $Repo pull --ff-only origin main
if ($LASTEXITCODE -ne 0) { throw 'Git pull failed; no files copied.' }
$paths = @(
  'app.py',
  'userm/stock_rotation.py', 'userm/stock_app.py',
  'userm/trajectory.py', 'userm/trajectory_charts.py',
  'scripts/refresh_stocks.py',
  '.github/workflows/update-stocks.yml',
  'requirements.txt','requirements-update.txt',
  'tests/test_sp500.py', 'tests/test_trajectory.py',
  'README_TRAJECTORY_V21.md',
  'data/stocks/README.md'
)
foreach ($rel in $paths) {
  $from = Join-Path $Source $rel
  $to = Join-Path $Repo $rel
  if (-not (Test-Path $from)) { throw "Missing package file: $from" }
  New-Item -ItemType Directory -Path (Split-Path $to -Parent) -Force | Out-Null
  Copy-Item -LiteralPath $from -Destination $to -Force
  Write-Host "Copied $rel"
}
Write-Host "`nFiles staged locally; NOT committed or pushed. Review:"
& git -C $Repo status --short
Write-Host "`nRun tests, then git add/commit/push. Instructions in INSTALL_SP500.md."

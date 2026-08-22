#Requires -Version 5.1
<#
.SYNOPSIS
  Push the current mode's branch to the matching remote.
#>
param(
  [switch]$ForceWithLease
)

$ErrorActionPreference = 'Stop'
$Root = Resolve-Path (Join-Path $PSScriptRoot '..')
Set-Location $Root

$modePath = Join-Path $Root '.git-mode'
if (-not (Test-Path $modePath)) {
  Write-Error "Mode unset. Run: .\scripts\git-mode.ps1 public  or  .\scripts\git-mode.ps1 private"
}
$mode = (Get-Content $modePath -Raw).Trim()
$branch = (git branch --show-current).Trim()

if ($mode -eq 'public') {
  if ($branch -ne 'main') {
    Write-Error "PUBLIC mode expects branch 'main' (current: $branch)."
  }
  $remote = 'github'
} elseif ($mode -eq 'private') {
  if ($branch -ne 'private') {
    Write-Error "PRIVATE mode expects branch 'private' (current: $branch)."
  }
  $remote = 'gitlab'
} else {
  Write-Error "Unknown mode: $mode"
}

$remoteUrl = (git remote get-url $remote 2>$null)
if (-not $remoteUrl) {
  Write-Error "Remote '$remote' is not configured."
}

if ($mode -eq 'private' -and $remoteUrl -match 'github\.com') {
  Write-Error "Refusing to push PRIVATE branch to a GitHub remote."
}
if ($mode -eq 'public' -and $remoteUrl -match 'gitlab') {
  Write-Warning "PUBLIC mode remote URL looks like GitLab: $remoteUrl"
}

if ($mode -eq 'public') {
  $trackedSecrets = git ls-files -- '.cursor' '.serena' '.env' '*.pem' 'credentials.json' '.streamlit/secrets.toml' 2>$null
  if ($trackedSecrets) {
    Write-Error @"
PUBLIC push blocked: secret paths are tracked on this branch:
$trackedSecrets
"@
  }
}

$gitArgs = @('push', '-u', $remote, "HEAD:refs/heads/$branch")
if ($ForceWithLease) {
  $gitArgs = @('push', '--force-with-lease', '-u', $remote, "HEAD:refs/heads/$branch")
}

Write-Host "Pushing $branch → $remote ($remoteUrl)"
& git @gitArgs
if ($LASTEXITCODE -ne 0) {
  exit $LASTEXITCODE
}
Write-Host "Done."

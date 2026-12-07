param(
  [Parameter(Mandatory = $true)]
  [string]$AppDir
)

$ErrorActionPreference = "SilentlyContinue"
$root = [System.IO.Path]::GetFullPath($AppDir)

& taskkill.exe /F /IM VideoTool.exe /T | Out-Null

Get-CimInstance Win32_Process | ForEach-Object {
  $path = $_.ExecutablePath
  if (-not $path) { return }
  $full = [System.IO.Path]::GetFullPath($path)
  if ($full.StartsWith($root, [StringComparison]::OrdinalIgnoreCase)) {
    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
  }
}

Get-Process | Where-Object { $_.MainWindowTitle -match '^VideoTool( v\d.*)?$' } | Stop-Process -Force -ErrorAction SilentlyContinue

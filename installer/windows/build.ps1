# VideoTool Windows インストーラーをビルドする。
# 事前: Python 3.10+ （ペイロード組み立て用）。Inno Setup 6 があれば Setup.exe まで作る。
$ErrorActionPreference = "Stop"
$env:PYTHONUTF8 = "1"
$Root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
Set-Location $Root

$Version = (Get-Content -Path (Join-Path $Root "VERSION") -Raw).Trim()
$Iss = Join-Path $PSScriptRoot "setup.iss"

Write-Host "VideoTool.exe を組み立てています..."
powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Root "tools\build_videotool_exe.ps1")
if ($LASTEXITCODE -ne 0) { throw "VideoTool.exe のビルドに失敗しました" }

Write-Host "ペイロードを組み立てています..."
python (Join-Path $Root "installer\prepare_payload.py") --target windows-amd64 --out (Join-Path $Root "installer\payload")
if ($LASTEXITCODE -ne 0) { throw "prepare_payload.py が失敗しました" }

$IsccCandidates = @(
    "${env:LocalAppData}\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles}\Inno Setup 6\ISCC.exe"
)
$Iscc = $IsccCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Iscc) {
    Write-Host "Inno Setup 6 が見つかりません。ペイロードは installer\payload にあります。"
    Write-Host "https://jrsoftware.org/isinfo.php から Inno Setup を入れて再実行してください。"
    exit 2
}

New-Item -ItemType Directory -Force -Path (Join-Path $Root "dist") | Out-Null
& $Iscc "/DMyAppVersion=$Version" $Iss
if ($LASTEXITCODE -ne 0) { throw "ISCC が失敗しました" }
Write-Host "完了: dist\VideoTool-Setup-x64.exe"

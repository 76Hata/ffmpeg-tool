#Requires -Version 5.1
$ErrorActionPreference = "Stop"
$Root = Resolve-Path (Join-Path $PSScriptRoot "..")
$CscCandidates = @(
    "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe",
    "$env:WINDIR\Microsoft.NET\Framework\v4.0.30319\csc.exe"
)
$Csc = $CscCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Csc) {
    throw "csc.exe not found"
}
$Out = Join-Path $Root "VideoTool.exe"
$Src = Join-Path $PSScriptRoot "videotool_launcher.cs"
& $Csc /nologo /target:winexe /optimize+ /out:$Out /r:System.Windows.Forms.dll /r:System.Drawing.dll $Src
if ($LASTEXITCODE -ne 0) { throw "csc failed" }
Write-Host "Wrote $Out"

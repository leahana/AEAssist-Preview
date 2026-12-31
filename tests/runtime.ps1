#Requires -Version 7.2
# 使用已生成的模拟器、扁平宿主目录和至少两个职业包验证真实加载行为。原始产物只读。
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$SimulatorDir,
    [Parameter(Mandatory)][string]$AcrDir,
    [Parameter(Mandatory)][string]$HostDir
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$runtime = Join-Path $PSScriptRoot '../scripts/Test-PreviewRuntime.ps1'
$root = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
$name = 'ae-preview-test-' + [guid]::NewGuid().ToString('N')
$temp = Join-Path $root $name

function Assert-Rejected([string]$Case, [string]$Expected) {
    $output = Join-Path $temp "$Case.json"
    try {
        & $runtime @options -ReportPath $output
    } catch {
        if ($_.Exception.Message -notmatch $Expected) { throw }
        if (Test-Path -LiteralPath $output) { throw "Unexpected success report: $Case" }
        return
    }
    throw "Unexpectedly accepted: $Case"
}

try {
    $source = @(Get-ChildItem -LiteralPath $AcrDir -Directory | Sort-Object Name | Select-Object -First 2)
    if ($source.Count -ne 2) { throw 'Pass an ACR directory containing at least two packaged jobs' }
    $acr = [IO.Directory]::CreateDirectory((Join-Path $temp 'ACR')).FullName
    $target = [IO.Directory]::CreateDirectory((Join-Path $temp 'host')).FullName
    Get-ChildItem -LiteralPath $HostDir -File -Filter '*.dll' | Copy-Item -Destination $target
    $manifest = Join-Path $target 'AEAssist4.json'
    Copy-Item -LiteralPath (Join-Path $HostDir 'AEAssist4.json') -Destination $manifest
    $options = @{ SimulatorDir = $SimulatorDir; HostDir = $target; AcrDir = $acr; Mode = 'acr' }
    Assert-Rejected 'empty' 'No ACR folders'

    foreach ($job in $source) {
        Copy-Item -LiteralPath $job.FullName -Destination $acr -Recurse
        $report = Join-Path $temp "$($job.Name).json"
        & $runtime @options -ReportPath $report
        $result = [IO.File]::ReadAllText($report) | ConvertFrom-Json
        $count = @(Get-ChildItem -LiteralPath $acr -Directory).Count
        if ($result.mode -ne 'acr' -or $result.jobs.Count -ne $count -or $result.jobs[-1] -cne $job.Name -or
            $result.checks -ne ($count + [int]($count -gt 1)) -or $result.rotations -lt $count -or
            $result.hostVersion -ne ([IO.File]::ReadAllText($manifest) | ConvertFrom-Json).AssemblyVersion) {
            throw "Unexpected runtime report for $($job.Name)"
        }
    }

    # 入口名正确但 DLL 不可加载时，模拟器本身可能返回退出码 0。
    $invalid = [IO.Directory]::CreateDirectory((Join-Path $temp 'mismatch/FakeAI')).FullName
    $options.AcrDir = Split-Path -Parent $invalid
    $entry = Join-Path $invalid 'FakeAI.dll'
    Copy-Item -LiteralPath (Join-Path $source[0].FullName 'AEAssist4.ACR.Common.dll') -Destination $invalid
    [IO.File]::WriteAllText($entry, 'not an assembly')
    Assert-Rejected 'invalid-entry' 'Missing expected active rotation|Headless smoke failed'
    Copy-Item -LiteralPath (Join-Path $source[0].FullName "$($source[0].Name).dll") -Destination $entry -Force
    Assert-Rejected 'wrong-identity' 'Missing expected active rotation|Headless smoke failed'

    $options.AcrDir = $acr
    $options.Mode = 'host'
    $bundled = [IO.Directory]::CreateDirectory((Join-Path $target 'ACR')).FullName
    Assert-Rejected 'missing-job' 'Bundled and staged ACR folders differ'
    foreach ($job in $source) { Copy-Item -LiteralPath $job.FullName -Destination $bundled -Recurse }
    [IO.File]::WriteAllText($manifest, '{"InternalName":"AEAssist4","AssemblyVersion":"0.0.0.0"}')
    Assert-Rejected 'wrong-version' 'Host manifest does not match'
    Write-Host 'Runtime checks passed: single, combined, empty, invalid DLL, wrong identity, missing job and wrong host version.'
} finally {
    $resolved = [IO.Path]::GetFullPath($temp)
    if ($resolved -eq (Join-Path $root $name) -and (Test-Path -LiteralPath $resolved)) {
        Remove-Item -LiteralPath $resolved -Recurse -Force
    }
}

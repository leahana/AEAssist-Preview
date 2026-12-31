#Requires -Version 7.2
# 仅在无发布权限的 Windows 构建任务执行。模拟器会在独立进程中加载待测 DLL。
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$SimulatorDir,
    [Parameter(Mandatory)][string]$AcrDir,
    [Parameter(Mandatory)][ValidateSet('acr', 'host')][string]$Mode,
    [Parameter(Mandatory)][string]$ReportPath,
    [string]$HostDir
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Invoke-HeadlessCheck([string]$Directory, [string[]]$ExpectedJobs) {
    $start = [Diagnostics.ProcessStartInfo]::new($dotnet)
    $start.WorkingDirectory = $sim
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.ArgumentList.Add('AEAssist4.Simulator.dll')
    $start.ArgumentList.Add('--headless-smoke')
    $start.ArgumentList.Add("--acr=$Directory")
    $process = [Diagnostics.Process]::Start($start)
    $label = $ExpectedJobs -join ','
    try {
        $stdout = $process.StandardOutput.ReadToEndAsync()
        $stderr = $process.StandardError.ReadToEndAsync()
        if (!$process.WaitForExit(90000)) {
            $process.Kill($true)
            $process.WaitForExit()
            throw "Headless smoke timed out ($label)"
        }
        if ($process.ExitCode -ne 0) {
            $type = [regex]::Match($stderr.Result, '\b[\w.]+Exception\b').Value
            throw "Headless smoke failed ($label), exit $($process.ExitCode) $type"
        }
        # 空目录也会得到退出码 0。必须核实帧数、实际加载数量和激活的包标识。
        $match = [regex]::Match($stdout.Result, '(?m)^headless-smoke ok: frames=(\d+) simMs=(\d+) loadedRotations=(\d+) active=AEAssist\.ACR\.([A-Za-z0-9]+)::\S+\r?$')
        if (!$match.Success -or [int]$match.Groups[1].Value -lt 10 -or [int]$match.Groups[2].Value -lt 1000 -or
            [int]$match.Groups[3].Value -lt $ExpectedJobs.Count -or $match.Groups[4].Value -cnotin $ExpectedJobs) {
            throw "Missing expected active rotation, load count or frames ($label)"
        }
        return [int]$match.Groups[3].Value
    } finally {
        $process.Dispose()
    }
}

$dotnet = (Get-Command dotnet -CommandType Application | Select-Object -First 1).Source
$SimulatorDir = (Get-Item -LiteralPath $SimulatorDir).FullName
$folders = @(Get-ChildItem -LiteralPath $AcrDir -Directory | Sort-Object Name)
if (!$folders.Count) { throw 'No ACR folders to test' }
$jobs = @($folders.Name)
$report = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($ReportPath)
$tempRoot = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
$tempName = 'ae-preview-smoke-' + [guid]::NewGuid().ToString('N')
$temp = Join-Path $tempRoot $tempName
$sim = Join-Path $temp 'Output/Release/Simulator'
try {
    [void][IO.Directory]::CreateDirectory($sim)
    # 不复制模拟器原有的 ACR、配置或日志。保留其测试替身和 Dalamud 依赖。
    Get-ChildItem -LiteralPath $SimulatorDir -File | Where-Object {
        $_.Extension -eq '.dll' -or $_.Name -like 'AEAssist4.Simulator.*.json'
    } | Copy-Item -Destination $sim
    if ($HostDir) {
        $HostDir = (Get-Item -LiteralPath $HostDir).FullName
        $manifest = [IO.File]::ReadAllText((Join-Path $HostDir 'AEAssist4.json')) | ConvertFrom-Json
        # 验整包时应加载 ZIP 中实际交付的目录，避免旧暂存目录恰好能加载而掩盖漏包。
        $bundled = Join-Path $HostDir 'ACR'
        if ($Mode -eq 'host' -and (Test-Path -LiteralPath $bundled -PathType Container)) {
            $folders = @(Get-ChildItem -LiteralPath $bundled -Directory | Sort-Object Name)
            if ($folders.Count -ne $jobs.Count -or ($folders.Name -join ',') -cne ($jobs -join ',')) {
                throw 'Bundled and staged ACR folders differ'
            }
        }
        # 宿主所提供的所有 AE 模块必须来自同一正式包或预览包，不能回落到模拟器自带的副本。
        foreach ($module in 'AEAssist4', 'AEAssist4.CombatRoutine.Contracts', 'AEAssist4.Jobs', 'AEAssist4.ImGuiEx',
                            'AEAssist4.Mechanics', 'AEAssist4.DutyFlow', 'AEAssist4.Scripting') {
            Copy-Item -LiteralPath (Join-Path $HostDir "$module.dll") -Destination $sim -Force
        }
        Copy-Item -LiteralPath (Join-Path $HostDir 'AEAssist4.json') -Destination $sim
    }
    $hostVersion = [Reflection.AssemblyName]::GetAssemblyName((Join-Path $sim 'AEAssist4.dll')).Version.ToString()
    if ($HostDir -and ($manifest.InternalName -cne 'AEAssist4' -or $manifest.AssemblyVersion -cne $hostVersion)) {
        throw "Host manifest does not match AEAssist4.dll $hostVersion"
    }

    $total = 0
    $checks = 0
    foreach ($folder in $folders) {
        $job = $folder.Name
        if ($job -cnotmatch '^[A-Za-z][A-Za-z0-9]*AI$') { throw 'Unexpected ACR directory name' }
        $isolated = Join-Path $temp "single/$job"
        $package = [IO.Directory]::CreateDirectory((Join-Path $isolated $job)).FullName
        foreach ($file in "$job.dll", 'AEAssist4.ACR.Common.dll') {
            Copy-Item -LiteralPath (Join-Path $folder.FullName $file) -Destination $package
        }
        $timeline = Join-Path $folder.FullName 'timeline-api.json'
        if (Test-Path -LiteralPath $timeline -PathType Leaf) { Copy-Item -LiteralPath $timeline -Destination $package }
        $total += Invoke-HeadlessCheck $isolated @($job)
        $checks++
    }
    if ($jobs.Count -gt 1) {
        # 各包可包含多个 rotation。再一起加载，检测合并后重复标识等引起的丢失。
        $all = Join-Path $temp 'all'
        [void][IO.Directory]::CreateDirectory($all)
        foreach ($job in $jobs) { Copy-Item -LiteralPath (Join-Path $temp "single/$job/$job") -Destination $all -Recurse }
        if ((Invoke-HeadlessCheck $all $jobs) -ne $total) { throw 'Combined ACR load count differs from isolated runs' }
        $checks++
    }
    $summary = [ordered]@{ mode = $Mode; jobs = $jobs; checks = $checks; hostVersion = $hostVersion; rotations = $total }
    [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($report))
    $summary | ConvertTo-Json -Compress | Set-Content -LiteralPath $report -Encoding utf8
} finally {
    $resolved = [IO.Path]::GetFullPath($temp)
    if ($resolved -eq (Join-Path $tempRoot $tempName) -and (Test-Path -LiteralPath $resolved)) {
        Remove-Item -LiteralPath $resolved -Recurse -Force
    }
}

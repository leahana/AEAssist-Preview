#requires -Version 5.1
<#
.SYNOPSIS
单职业 AEAssist 预览包安装、查询与还原。修改前请先停用 AEAssist。
.EXAMPLE
.\Install-AcrPreview.ps1 -Action Install -Job SamuraiAI -Target 1.8.4 -DataRoot D:\MyAEData
#>
[CmdletBinding(SupportsShouldProcess, ConfirmImpact='High')]
param(
    [ValidateSet('Install','Status','Restore')][string]$Action = 'Status',
    [Parameter(Mandatory)][string]$Job,
    [string]$DataRoot,
    [string]$Target,
    [string]$Tag,
    [string]$LocalDir
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$releaseRoot = 'https://github.com/leahana/AEAssist-Preview/releases/download'
$indexRoot = 'https://raw.githubusercontent.com/leahana/AEAssist-Preview/channels/acr'
$zipLimit = 32MB
$utf8 = [Text.UTF8Encoding]::new($false, $true)

# 检查已存在的每一段，包括根目录的祖先。移动旧包时也不接纳内部链接。
function Assert-PreviewPath([string]$Path, [switch]$Tree) {
    $segment = $Path
    while ($segment) {
        try {
            if ([IO.File]::GetAttributes($segment) -band [IO.FileAttributes]::ReparsePoint) {
                throw "不支持链接、联接或重解析点，请改用普通目录。$segment"
            }
        } catch [IO.FileNotFoundException] {
        } catch [IO.DirectoryNotFoundException] {}
        $segment = [IO.Path]::GetDirectoryName($segment)
    }
    if ($Tree -and [IO.Directory]::Exists($Path)) {
        $pending = [Collections.Generic.Stack[IO.DirectoryInfo]]::new()
        $pending.Push([IO.DirectoryInfo]::new($Path))
        while ($pending.Count) {
            foreach ($item in $pending.Pop().EnumerateFileSystemInfos()) {
                if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
                    throw "包目录内存在链接或重解析点。$($item.FullName)"
                }
                if ($item -is [IO.DirectoryInfo]) { $pending.Push($item) }
            }
        }
    }
}

function Read-PreviewBytes([IO.Stream]$Stream, [long]$Limit) {
    $buffer = [byte[]]::new(65536)
    $output = [IO.MemoryStream]::new()
    try {
        while (($count = $Stream.Read($buffer, 0, $buffer.Length)) -gt 0) {
            if ($output.Length + $count -gt $Limit) { throw '文件超出大小限制。' }
            $output.Write($buffer, 0, $count)
        }
        return ,$output.ToArray()
    } finally {
        $Stream.Dispose()
        $output.Dispose()
    }
}

function Get-PreviewBytes([string]$Name, [string]$Url, [long]$Limit) {
    if ($LocalDir) {
        $path = Join-Path $LocalDir $Name
        Assert-PreviewPath $path
        return ,(Read-PreviewBytes ([IO.File]::OpenRead($path)) $Limit)
    }
    Add-Type -AssemblyName System.Net.Http
    $tls = [Net.ServicePointManager]::SecurityProtocol
    $handler = [Net.Http.HttpClientHandler]::new()
    $handler.AllowAutoRedirect = $false
    $client = [Net.Http.HttpClient]::new($handler)
    try {
        $client.DefaultRequestHeaders.UserAgent.ParseAdd('AEAssist-Preview/1.0')
        $client.MaxResponseContentBufferSize = $Limit
        [Net.ServicePointManager]::SecurityProtocol = $tls -bor [Net.SecurityProtocolType]::Tls12
        [uri]$uri = $Url
        $hosts = @('github.com','raw.githubusercontent.com','release-assets.githubusercontent.com','objects.githubusercontent.com')
        for ($hop = 0; $hop -lt 5; $hop++) {
            if ($uri.Scheme -ne 'https' -or $uri.Port -ne 443 -or $uri.UserInfo -or $uri.Host -notin $hosts) {
                throw '下载地址或重定向来源不受支持。'
            }
            try { $response = $client.GetAsync($uri).GetAwaiter().GetResult() }
            catch { throw "无法获取 $Name。请检查网络或文件大小。" }
            try {
                if ([int]$response.StatusCode -in 301,302,303,307,308) {
                    $uri = [uri]::new($uri, $response.Headers.Location)
                    continue
                }
                if ([int]$response.StatusCode -ne 200) { throw "下载 $Name 失败，HTTP $([int]$response.StatusCode)。请确认版本和职业已发布。" }
                return ,$response.Content.ReadAsByteArrayAsync().GetAwaiter().GetResult()
            } finally { $response.Dispose() }
        }
        throw '下载重定向次数过多。'
    } finally {
        $client.Dispose()
        [Net.ServicePointManager]::SecurityProtocol = $tls
    }
}

function Get-PreviewDigest([byte[]]$Bytes) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { [BitConverter]::ToString($sha.ComputeHash($Bytes)).Replace('-', '').ToLowerInvariant() }
    finally { $sha.Dispose() }
}

function Get-PreviewBundle {
    $json = "acr-$Job.json"
    $address = if ($Tag) { "$releaseRoot/$Tag/$json" } else { "$indexRoot/$Target/$Job.json" }
    $bytes = Get-PreviewBytes $json $address 1MB
    $raw = $utf8.GetString($bytes).TrimStart([char]0xFEFF).Trim()
    if (!$raw.StartsWith('{')) { throw '清单应为 JSON 对象。' }
    $info = $raw | ConvertFrom-Json
    foreach ($key in 'kind','job','target','sourceSha','sha256','tag') {
        if ($info.$key -isnot [string]) { throw "清单字段 $key 应为字符串。" }
    }
    foreach ($key in 'size','contractVersion','schemaVersion') {
        if ($info.$key -isnot [int] -and $info.$key -isnot [long]) { throw "清单字段 $key 应为整数。" }
    }
    if ($info.schemaVersion -ne 1 -or $info.kind -cne 'acr' -or $info.job -cne $Job -or $info.target -cne $Target) {
        throw "清单与当前职业或宿主版本不符，要求 $Job / $Target。"
    }
    if ($info.contractVersion -notin 1,2,3 -or $info.sourceSha -cnotmatch '\A[0-9a-f]{40}\z' -or
        $info.sha256 -cnotmatch '\A[0-9a-f]{64}\z' -or
        $info.size -lt 1 -or $info.size -gt $zipLimit) { throw '清单契约、哈希或文件大小无效。' }
    if (($Tag -and $info.tag -cne $Tag) -or $info.tag -cnotmatch '\Apreview-[0-9]+-[0-9]+\z' -and
        !($LocalDir -and $info.tag -cmatch '\Alocal-[0-9]+-[0-9]+\z')) { throw '无效的预览版本标签。' }
    $url = "$releaseRoot/$($info.tag)/$Job.zip"
    if ((!$LocalDir -or ![string]::IsNullOrEmpty($info.url)) -and
        ($info.url -isnot [string] -or ![string]::Equals($info.url, $url, [StringComparison]::Ordinal))) {
        throw '清单中的下载地址与预览仓库不匹配。'
    }
    $payload = Get-PreviewBytes "$Job.zip" $url $info.size
    if ($payload.Length -ne $info.size -or (Get-PreviewDigest $payload) -cne $info.sha256) {
        throw 'ZIP 大小或 SHA-256 校验失败。'
    }
    return @{ Info = $info; Bytes = $payload }
}

# 所有输出文件名来自本地白名单。拒绝重复、跨目录、混入其他宿主 DLL 等情形。
function Expand-PreviewBundle([byte[]]$Bytes) {
    $files = @{}
    Add-Type -AssemblyName System.IO.Compression
    $stream = [IO.MemoryStream]::new($Bytes, $false)
    $zip = [IO.Compression.ZipArchive]::new($stream, [IO.Compression.ZipArchiveMode]::Read)
    $required = @("$Job.dll", 'AEAssist4.ACR.Common.dll')
    $allowed = @{}
    foreach ($name in ($required + @('timeline-api.json','LICENSE'))) { $allowed["$Job/$name"] = $name }
    try {
        $remaining = 64MB
        foreach ($entry in $zip.Entries) {
            $name = $allowed[$entry.FullName]
            $link = ($entry.ExternalAttributes -band 0x400) -or ((($entry.ExternalAttributes -shr 16) -band 0xF000) -eq 0xA000)
            if (!$name -or $link -or ![string]::Equals($entry.FullName, "$Job/$name", [StringComparison]::Ordinal) -or
                $entry.Length -le 0 -or $entry.Length -gt $remaining) {
                throw 'ZIP 包内文件名、目录、重复项或解压大小不符合预览包规则。'
            }
            $allowed.Remove($entry.FullName)
            $content = Read-PreviewBytes $entry.Open() $entry.Length
            if ($content.Length -ne $entry.Length) { throw 'ZIP 文件内容不完整。' }
            $remaining -= $content.Length
            $files[$name] = $content
        }
        foreach ($name in $required) {
            if ($allowed["$Job/$name"]) { throw "ZIP 缺少 $name。" }
        }
        return $files
    } finally {
        $zip.Dispose()
        $stream.Dispose()
    }
}

if ($Job -cnotmatch '\A[A-Z][A-Za-z0-9]{0,48}AI\z') { throw '职业包名无效，例如 SamuraiAI。' }
if ($DataRoot -notmatch '\A[A-Za-z]:[\\/]' -or ![IO.Directory]::Exists($DataRoot)) {
    throw '请用 -DataRoot 明确指定现有的 AEAssist4 数据根目录绝对路径。若已设置 DataRootOverride，请使用该路径。'
}
$root = [IO.Path]::GetFullPath($DataRoot).TrimEnd('\','/')
if ($root.Length -le 2 -or $root -match '[\\/](ACR|\.acr-preview|installedPlugins)([\\/]|$)') {
    throw '请指定 AEAssist4 数据根目录，避免选择插件安装目录、ACR 子目录或磁盘根目录。'
}
if ($Action -eq 'Install') {
    if ($Target -notmatch '\A[0-9]{1,5}(\.[0-9]{1,5}){2,3}\z') { throw '安装须用 -Target 指定当前宿主版本，例如 1.8.4.0。' }
    if ($Target.Split('.').Length -eq 3) { $Target += '.0' }
    $Target = ([version]$Target).ToString(4)
    foreach ($component in $Target.Split('.')) {
        if ([int]$component -gt 65534) { throw '宿主版本号超出程序集版本范围。' }
    }
    if ($PSBoundParameters.ContainsKey('LocalDir') -and [string]::IsNullOrWhiteSpace($LocalDir)) {
        throw '已指定 -LocalDir，离线目录路径不能为空。'
    }
    if ($PSBoundParameters.ContainsKey('Tag') -and ($LocalDir -or $Tag -cnotmatch '\Apreview-[0-9]+-[0-9]+\z')) { throw '-Tag 须为 preview-数字-数字，且不能与 -LocalDir 同用。' }
    if ($LocalDir) {
        $LocalDir = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($LocalDir)
        if ($LocalDir -notmatch '\A[A-Za-z]:[\\/]' -or ![IO.Directory]::Exists($LocalDir)) { throw '离线预览包目录不存在或不是本地目录。' }
    }
}
$acr = Join-Path $root 'ACR'
$live = Join-Path $acr $Job
$vault = Join-Path (Join-Path $root '.acr-preview') $Job
$original = Join-Path $vault 'original'
$builtIn = Join-Path $vault 'from-built-in'
$current = Join-Path $vault 'current.json'
$lockPath = Join-Path $vault 'operation.lock'
$run = [guid]::NewGuid().ToString('N')
$saved = Join-Path $vault "saved-$run"
$stage = Join-Path $vault "staged-$run"

Assert-PreviewPath $live -Tree
Assert-PreviewPath $lockPath
if ($Action -ne 'Status') {
    if (!$PSCmdlet.ShouldProcess($live, "$Action $Job $Target（请先停用 AEAssist，备份保留在 $vault）")) { return }
}
if ($Action -eq 'Install') {
    $bundle = Get-PreviewBundle
    $files = Expand-PreviewBundle $bundle.Bytes
    Assert-PreviewPath $lockPath
    [void][IO.Directory]::CreateDirectory($vault)
}
$lock = $null
try {
    if ([IO.Directory]::Exists($vault)) {
        # 查询不创建文件。修改在锁内复检路径，禁止同一职业的并发切换。
        if ($Action -ne 'Status') { $lock = [IO.File]::Open($lockPath, 'OpenOrCreate', 'ReadWrite', 'None') }
        elseif ([IO.File]::Exists($lockPath)) { $lock = [IO.File]::Open($lockPath, 'Open', 'Read', 'None') }
    }
    foreach ($dir in @($live,$original,$builtIn,$stage,$saved)) {
        Assert-PreviewPath $dir -Tree
        if ([IO.File]::Exists($dir)) { throw "目标应为目录，发现同名文件。$dir" }
    }
    Assert-PreviewPath $current
    $hasLive = [IO.Directory]::Exists($live)
    $hasOriginal = [IO.Directory]::Exists($original)
    $fromBuiltIn = [IO.Directory]::Exists($builtIn)
    $hasRecord = [IO.File]::Exists($current)
    $active = $hasOriginal -or $fromBuiltIn
    if (($hasOriginal -and $fromBuiltIn) -or (!$active -and $hasRecord) -or [IO.Directory]::Exists($current)) {
        throw "备份记录不一致，已停止。请检查 $vault。"
    }
    if ($Action -eq 'Status') {
        if (!$active) {
            if ($hasLive) { "外部用户包 $live" } else { "未安装预览，当前由内置包接管 $Job。" }
        } elseif (!$hasLive -or !$hasRecord) {
            "上次操作未完成，可使用 Restore 恢复。备份目录 $vault"
        } else {
            $record = [IO.File]::ReadAllText($current, $utf8) | ConvertFrom-Json
            $items = @([IO.DirectoryInfo]::new($live).EnumerateFileSystemInfos())
            $modified = $items.Count -ne @($record.files.PSObject.Properties).Count
            foreach ($item in $items) {
                $expected = $record.files.PSObject.Properties[$item.Name]
                if (!$expected -or $item -isnot [IO.FileInfo] -or $item.Length -gt 64MB -or
                    (Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256).Hash -ne $expected.Value) { $modified = $true; break }
            }
            "安装记录 $Job · $($record.tag) · AE $($record.target) · $($record.sourceSha)"
            if ($modified) { '检测到本地修改。更新或还原时会保留整个当前目录。' }
            "预览目录 $live"
            "备份目录 $vault"
        }
        return
    }

    # 原始目录或内置标记在整个测试周期内保持不变。恢复不依赖清单内容，也无需联网。
    if ($Action -eq 'Restore') {
        if (!$active) { "没有可还原的 $Job 预览。"; return }
        [void][IO.Directory]::CreateDirectory($acr)
        if ($hasLive) { [IO.Directory]::Move($live, $saved) }
        try {
            if ($hasRecord) { [IO.File]::Move($current, "$saved.json") }
            if ($hasOriginal) { [IO.Directory]::Move($original, $live) }
            else { [IO.Directory]::Move($builtIn, "$saved.empty") }
        } catch {
            if ($hasLive) { [IO.Directory]::Move($saved, $live) }
            if ($hasRecord -and [IO.File]::Exists("$saved.json")) { [IO.File]::Move("$saved.json", $current) }
            throw
        }
        if ($hasLive) { "已保留整个测试目录及其后续修改 $saved" }
        if ($hasOriginal) { "已恢复原用户包 $live" } else { "已恢复内置包 $Job。" }
        return
    }

    if ($active -and (!$hasLive -or !$hasRecord)) { throw '上次操作未完成，请先执行 Restore。' }
    [void][IO.Directory]::CreateDirectory($acr)
    [void][IO.Directory]::CreateDirectory($stage)
    $record = @{tag=$bundle.Info.tag; target=$Target; sourceSha=$bundle.Info.sourceSha; sha256=$bundle.Info.sha256; files=@{}}
    foreach ($name in $files.Keys) {
        [IO.File]::WriteAllBytes((Join-Path $stage $name), $files[$name])
        $record.files[$name] = Get-PreviewDigest $files[$name]
    }
    [IO.File]::WriteAllText("$stage.json", ($record | ConvertTo-Json -Depth 3), $utf8)
    $before = if ($active) { $saved } else { $original }
    if ($hasLive) { [IO.Directory]::Move($live, $before) }
    else { [void][IO.Directory]::CreateDirectory($builtIn) }
    $switched = $false
    try {
        [IO.Directory]::Move($stage, $live)
        $switched = $true
        if ($hasRecord) { [IO.File]::Replace("$stage.json", $current, "$saved.json") }
        else { [IO.File]::Move("$stage.json", $current) }
    } catch {
        if ($switched) { [IO.Directory]::Move($live, $stage) }
        if ($hasLive) { [IO.Directory]::Move($before, $live) }
        else { [IO.Directory]::Move($builtIn, "$saved.empty") }
        throw
    }
    if ($hasLive) { "已保留原目录及其全部文件 $before" }
    "已安装 $Job · $($bundle.Info.tag) · AE $Target。请重新启用插件并检查加载路径 $live"
} finally {
    if ($lock) { $lock.Dispose() }
}

#requires -Version 5.1
# 只在全新临时目录内构造 ZIP，不访问网络或游戏配置。
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression
$installer = Join-Path (Split-Path $PSScriptRoot -Parent) 'Install-AcrPreview.ps1'
$temp = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
$id = 'acr-preview-test-' + [guid]::NewGuid().ToString('N')
$lab = Join-Path $temp $id
$data = Join-Path $lab '模拟 数据根'
$packages = Join-Path $lab '测试包'
$manifest = Join-Path $packages 'acr-SamuraiAI.json'
$archive = Join-Path $packages 'SamuraiAI.zip'
$live = Join-Path $data 'ACR\SamuraiAI'
$entry = Join-Path $live 'SamuraiAI.dll'
$vault = Join-Path $data '.acr-preview\SamuraiAI'
$other = Join-Path $data 'ACR\MachinistAI'
$utf8 = [Text.UTF8Encoding]::new($false)
$base = @{ Job='SamuraiAI'; DataRoot=$data; Confirm=$false }
$install = $base + @{ Action='Install'; Target='1.8.4'; LocalDir=$packages }
$script:checks = 0

function Assert-Condition([bool]$Condition, [string]$Label) {
    if (!$Condition) { throw "未通过 $Label" }
    $script:checks++
}

function Assert-Rejected([scriptblock]$Operation, [string]$Pattern) {
    try { & $Operation | Out-Null }
    catch {
        Assert-Condition ($_.Exception.Message -match $Pattern) "意外错误 $($_.Exception.Message)，预期 $Pattern"
        return
    }
    throw "操作不应成功，预期 $Pattern"
}

function New-TestPackage([string]$Text, [string[]]$Extras = @(), [hashtable]$Override = @{}, [switch]$Link, [switch]$NoCommon) {
    $stream = [IO.File]::Create($archive)
    $zip = [IO.Compression.ZipArchive]::new($stream, [IO.Compression.ZipArchiveMode]::Create)
    try {
        $names = @('SamuraiAI/SamuraiAI.dll') + $Extras
        if (!$NoCommon) { $names += 'SamuraiAI/AEAssist4.ACR.Common.dll' }
        foreach ($path in $names) {
            $file = $zip.CreateEntry($path)
            if ($Link) { $file.ExternalAttributes = 0x400 }
            $part = $file.Open()
            $bytes = $utf8.GetBytes($Text)
            $part.Write($bytes,0,$bytes.Length)
            $part.Dispose()
        }
    } finally { $zip.Dispose(); $stream.Dispose() }
    $info = @{
        schemaVersion=1; kind='acr'; job='SamuraiAI'; target='1.8.4.0'; contractVersion=3
        tag='local-1-1'; url=''; sourceSha=('a' * 40); size=([IO.FileInfo]::new($archive)).Length
        sha256=(Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant()
    }
    foreach ($key in $Override.Keys) { $info[$key]=$Override[$key] }
    [IO.File]::WriteAllText($manifest, ($info | ConvertTo-Json), $utf8)
}

try {
    [void][IO.Directory]::CreateDirectory($packages)
    [void][IO.Directory]::CreateDirectory($other)
    [IO.File]::WriteAllText((Join-Path $other 'keep.txt'), 'other')
    Assert-Condition ((& $installer @base) -match '内置') '默认仅查询'
    Assert-Condition (![IO.Directory]::Exists($vault)) '查询不创建记录'
    New-TestPackage 'first'
    & $installer @install -WhatIf | Out-Null
    Assert-Condition (![IO.Directory]::Exists($live)) 'WhatIf 不能写入'
    & $installer @install | Out-Null
    Assert-Condition ([IO.File]::ReadAllText($entry) -eq 'first') '首次安装'
    Assert-Condition ((& $installer @base -Action Status) -join ' ' -match 'local-1-1') '可查版本'
    Assert-Condition ((& $installer @base) -join ' ' -notmatch '本地修改') '新安装文件完整'
    [IO.File]::WriteAllText($entry, 'edited')
    Assert-Condition ((& $installer @base) -join ' ' -match '本地修改') '识别文件内容改动'
    & $installer @base -Action Restore | Out-Null
    Assert-Condition (![IO.Directory]::Exists($live)) '无用户包时移出整个目录'
    & $installer @base -Action Restore | Out-Null

    [void][IO.Directory]::CreateDirectory($live)
    [IO.File]::WriteAllText($entry, 'original')
    New-TestPackage 'first' -Extras 'SamuraiAI/LICENSE','SamuraiAI/timeline-api.json'
    & $installer @install | Out-Null
    Assert-Condition ([IO.File]::ReadAllText((Join-Path $vault 'original\SamuraiAI.dll')) -eq 'original') '备份同名用户目录'
    [IO.File]::WriteAllText((Join-Path $live 'user.txt'), '自定义')
    Assert-Condition ((& $installer @base) -join ' ' -match '本地修改') '识别新增用户文件'
    New-TestPackage 'second' -Override @{ tag='preview-2-1'; url='https://github.com/leahana/AEAssist-Preview/releases/download/preview-2-1/SamuraiAI.zip' }
    & $installer @install | Out-Null
    Assert-Condition ([IO.File]::ReadAllText($entry) -eq 'second') '更新'
    Assert-Condition (![IO.File]::Exists((Join-Path $live 'timeline-api.json'))) '无上次遗留文件'
    $savedFiles = Get-ChildItem -LiteralPath $vault -Directory -Filter 'saved-*' | ForEach-Object { Join-Path $_.FullName 'user.txt' } | Where-Object { [IO.File]::Exists($_) }
    Assert-Condition ([IO.File]::ReadAllText($savedFiles) -eq '自定义') '保留更新前用户添加的文件'

    foreach ($bad in '../evil.txt','/other.dll','SamuraiAI/../evil.txt','SamuraiAI/SamuraiAI.dll','SamuraiAI/AEAssist4.dll','SamuraiAI/samuraiai.dll','MachinistAI/MachinistAI.dll','SamuraiAI\bad.dll') {
        New-TestPackage 'bad' -Extras $bad
        Assert-Rejected { & $installer @install } 'ZIP 包内'
    }
    foreach ($bad in @(
        @{target='1.8.3.0'}, @{job='BardAI'}, @{sha256=('0' * 64)}, @{kind='host'},
        @{sha256=@('0' * 64)}, @{size=1.2}, @{schemaVersion='1'}, @{target=@('1.8.4.0')},
        @{contractVersion=999}, @{tag='local-9-1/../../evil'}, @{url='https://example.invalid/SamuraiAI.zip'}
    )) {
        New-TestPackage 'bad' -Override $bad
        Assert-Rejected { & $installer @install } '清单|ZIP|预览版本标签'
    }
    New-TestPackage 'bad' -Link
    Assert-Rejected { & $installer @install } 'ZIP 包内'
    New-TestPackage 'bad' -NoCommon
    Assert-Rejected { & $installer @install } 'ZIP 缺少'
    New-TestPackage 'third'
    Assert-Rejected { & $installer @base -Action Install -Target 1.8.4 -LocalDir '' } '离线目录'
    Assert-Rejected { & $installer @base -Action Install -Target 1.8.4 -Tag '' } 'Tag'
    Assert-Rejected { & $installer @base -Action Install -Target 1.8.4.99999 -LocalDir $packages } '超出程序集'
    Assert-Rejected { & $installer -Action Restore -DataRoot $data -Job '../OtherAI' -Confirm:$false } '职业包名无效'
    Assert-Rejected { & $installer -Action Install -DataRoot (Join-Path $data 'ACR') -Job SamuraiAI -Target 1.8.4 -LocalDir $packages -Confirm:$false } '数据根目录'
    $guard = [IO.File]::Open((Join-Path $vault 'operation.lock'),'Open','ReadWrite','None')
    try { Assert-Rejected { & $installer @install } 'operation\.lock|open|打开' } finally { $guard.Dispose() }
    Assert-Condition ([IO.File]::ReadAllText($entry) -eq 'second') '失败路径未更改活跃包'
    Assert-Condition (![IO.File]::Exists((Join-Path $lab 'evil.txt'))) '没有 ZIP 越界写入'

    # 后续安装遇到记录文件被占用时，目录切换也必须回滚。
    $guard = [IO.File]::Open((Join-Path $vault 'current.json'),'Open','ReadWrite','None')
    try {
        Assert-Rejected { & $installer @install } 'Replace|current\.json'
        Assert-Rejected { & $installer @base -Action Restore } 'Move|current\.json'
    } finally { $guard.Dispose() }
    Assert-Condition ([IO.File]::ReadAllText($entry) -eq 'second') '记录替换失败时自动回滚'
    & $installer @base -Action Restore | Out-Null
    Assert-Condition ([IO.File]::ReadAllText($entry) -eq 'original') '多次安装后仍还原首次备份'
    Assert-Condition ([IO.File]::ReadAllText((Join-Path $other 'keep.txt')) -eq 'other') '其他职业始终不变'

    # 模拟已完成备份、尚未切入新目录时进程退出。
    [IO.Directory]::Move($live, (Join-Path $vault 'original'))
    & $installer @base -Action Restore | Out-Null
    Assert-Condition ([IO.File]::ReadAllText($entry) -eq 'original') '中断后可恢复'
    $junction = Join-Path $live 'external'
    $linkedRoot = Join-Path $lab 'linked'
    try {
        New-Item -ItemType Junction -Path $junction -Target $other -ErrorAction Stop | Out-Null
        Assert-Rejected { & $installer @install } '重解析点'
        New-Item -ItemType Junction -Path $linkedRoot -Target $data -ErrorAction Stop | Out-Null
        Assert-Rejected { & $installer -Action Restore -DataRoot $linkedRoot -Job SamuraiAI -Confirm:$false } '重解析点'
    } finally {
        if ([IO.Directory]::Exists($junction)) { [IO.Directory]::Delete($junction) }
        if ([IO.Directory]::Exists($linkedRoot)) { [IO.Directory]::Delete($linkedRoot) }
    }
    "PASS PowerShell $($PSVersionTable.PSVersion) / $script:checks checks"
} finally {
    if ([IO.Directory]::Exists($lab)) {
        $resolved = (Resolve-Path -LiteralPath $lab).ProviderPath
        if ($resolved -ne [IO.Path]::Combine($temp,$id) -or ([IO.File]::GetAttributes($resolved) -band [IO.FileAttributes]::ReparsePoint)) {
            throw '测试目录路径异常，未清理。'
        }
        Remove-Item -LiteralPath $resolved -Recurse
    }
}

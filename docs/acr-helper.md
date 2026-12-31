# 在 Windows 上单独测试一个职业

适用于 Windows PowerShell 5.1 和 PowerShell 7。只切换一个职业的外部 ACR 目录。AE 宿主、其他职业和正式订阅源都不需要换。

1. 在 AE 中确认**当前宿主版本**和**实际数据根目录**。默认通常是 `pluginConfigs\AEAssist4`。已设置 `DataRootOverride` 时用它指向的目录。传入完整本地路径，不要再加 `\ACR`。
2. 从 [测试仓库](https://github.com/leahana/AEAssist-Preview/blob/main/Install-AcrPreview.ps1) 下载并检查 `Install-AcrPreview.ps1`。ACR 会在游戏进程内运行，只使用可信的脚本和包。
3. **脱战并停用 AEAssist**，在脚本所在目录打开 PowerShell。先按实际情况改下面三项。脚本不会自动读取宿主版本，`-Target` 须与已安装的版本相符。三段版本会补 `.0`。

```powershell
$data = 'D:\实际路径\pluginConfigs\AEAssist4'
$job = 'SamuraiAI'
$target = '1.8.4.0'
```

## 安装或更新

下面三种方式选一种。默认会提示确认，未确认前不切换目录。

```powershell
# 固定测试渠道，重复运行可更新该职业
.\Install-AcrPreview.ps1 -Action Install -DataRoot $data -Job $job -Target $target

# 单次版本，按发布页替换实际标签
.\Install-AcrPreview.ps1 -Action Install -DataRoot $data -Job $job -Target $target -Tag preview-123-1

# 离线包，该目录下应有 acr-SamuraiAI.json 和 SamuraiAI.zip，保留职业 ZIP 不解压
.\Install-AcrPreview.ps1 -Action Install -DataRoot $data -Job $job -Target $target -LocalDir 'D:\测试包'
```

脚本核对清单的宿主版本、职业、来源与包的大小、SHA-256 和目录结构。找不到对应清单时，请确认该职业已针对该版本发布。不要通过改版本号跳过兼容检查。

完成后重新启用 AE，在战斗循环中核对职业和实际加载路径 `<数据根>\ACR\SamuraiAI\SamuraiAI.dll`。同名用户目录优先于内置包。改测整包前请先还原独立预览，避免把用户目录里的旧版本当成新整包里的职业包。

## 查询和还原

```powershell
.\Install-AcrPreview.ps1 -Action Status -DataRoot $data -Job $job

# 还原前也要停用 AE，完成后再启用
.\Install-AcrPreview.ps1 -Action Restore -DataRoot $data -Job $job
```

- 查询和还原可离线执行。查询显示本地安装记录与文件变更，游戏实际加载情况以 AE 为准。
- 首次安装时的外部用户包会移至 `<数据根>\.acr-preview\<职业>\original`。即使更新多次，还原也会恢复这个原包。原先没有用户包时，脚本移出整个测试目录，让内置包接管。
- 每次更新或还原都会把当时的完整测试目录保存在同一备份区的 `saved-*` 中，包括自己新增或修改的文件。请勿删除整块备份区。确认还原成功且不再需要旧文件后，才手动整理这些历史目录。
- 遇到文件占用时，先停用 AE 并关闭占用文件的程序。意外中断后先查询，出现未完成提示时执行还原。若备份记录不一致，请保留现有文件并人工核对。

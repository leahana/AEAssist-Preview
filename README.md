# AEAssist Preview

用于临时测试 [leahana/AEAssist](https://github.com/leahana/AEAssist) 和 [AEAssistDev/AEAssist](https://github.com/AEAssistDev/AEAssist) 的独立职业包、宿主、底层和 UI。这里的构建由社区维护，仅供自愿测试。

**收到单次链接时，请按那一版的说明安装。** 单次链接锁定版本。下方的固定渠道会随测试进度更新。预发布附件、构建记录和说明均公开，请勿提交个人配置或日志。

| 想测试什么 | 入口 | 如何结束 |
|---|---|---|
| 单独测试一个或多个职业，保留现有宿主 | [下载助手](https://raw.githubusercontent.com/leahana/AEAssist-Preview/main/Install-AcrPreview.ps1) · [安装步骤](docs/acr-helper.md) | 逐职业执行 `Restore` |
| 测试完整插件、底层和界面 | [固定整包源](https://raw.githubusercontent.com/leahana/AEAssist-Preview/channels/host/pluginmaster.json) | 保留配置，切回正式源重新安装 |
| 固定到某次实验 | [单次预发布](https://github.com/leahana/AEAssist-Preview/releases) | 按同类测试的步骤恢复 |

[查看当前渠道和上一个版本](https://github.com/leahana/AEAssist-Preview/blob/channels/index.json) · [发起构建](https://github.com/leahana/AEAssist-Preview/actions/workflows/build-preview.yml) · [更新固定渠道](https://github.com/leahana/AEAssist-Preview/actions/workflows/promote-preview.yml)

**自己发起测试时**，在 [Build preview](https://github.com/leahana/AEAssist-Preview/actions/workflows/build-preview.yml) 点 **Run workflow**，工作流分支保持 `main`。用 `source` 和 `ref` 选择已推送的 AE 源码。测职业选 `acr`，填写职业名和测试者的宿主版本。测底层或 UI 选 `host`。默认只构建，勾选 `share` 才生成可分享的单次链接。验收后再用 [Promote preview](https://github.com/leahana/AEAssist-Preview/actions/workflows/promote-preview.yml) 更新固定源。[参数示例与命令](docs/maintainer.md)

## 独立 ACR

先确认已安装的 **AE 四段版本** 和 **数据根目录**。例如正式版 1.8.4 对应 1.8.4.0。独立包只用于指定版本。没有对应清单时先联系测试发起人，不要改版本号强装。

脱战并停用 AE。把下载并检查过的 `Install-AcrPreview.ps1` 保存到本地，打开 Windows PowerShell 5.1 或 PowerShell 7，进入脚本目录。以下路径、版本和职业按实际替换。

```powershell
$data = 'D:\实际路径\pluginConfigs\AEAssist4'
.\Install-AcrPreview.ps1 -Action Install -Job SamuraiAI -Target 1.8.4.0 -DataRoot $data
.\Install-AcrPreview.ps1 -Action Status -Job SamuraiAI -DataRoot $data
```

重新启用 AE，确认加载路径为 `<数据根>\ACR\SamuraiAI\SamuraiAI.dll`。测试多个职业时分别安装。安装其他版本、离线安装及备份位置见[助手说明](docs/acr-helper.md)。如不使用脚本，先将原同名目录完整备份到 ACR 外，核对预发布的 SHA-256 后，把 ZIP 里的职业目录解压进实际数据根下的 `ACR`。

## 整包和 UI

正式版和预览版共用 `InternalName=AEAssist4`、配置和用户数据，不能同时加载。先备份配置与自定义数据。**同名外部 ACR 优先于内置包**，整包测试前先还原独立包。

1. 脱战停用 AE。首次换源时，停用其他 AEAssist4 来源，保留配置卸载已装插件。
2. 在 `/xlsettings` → 实验性 → 自定义插件库添加下面的固定源。若只参加单次测试，改用对应预发布页面的 `pluginmaster.json` 地址。
3. 在 `/xlplugins` 刷新并安装 **AEAssist4 · 临时测试版**。检查版本与测试说明是否匹配。同一固定源后续可刷新升级。

```text
https://raw.githubusercontent.com/leahana/AEAssist-Preview/channels/host/pluginmaster.json
```

## Restore

**还原独立包**。停用 AE 后，在脚本目录用此前相同的数据根和职业执行下面的命令。原来有外部包时恢复该目录，否则移出整个预览目录，由内置包接管。手动安装的用户请移出整个测试目录，再还原备份。

```powershell
.\Install-AcrPreview.ps1 -Action Restore -Job SamuraiAI -DataRoot $data
```

**恢复正式版**。停用插件和测试源，保留配置卸载测试版。启用[上游正式源](https://github.com/AEAssistDev/AEAssist/releases/latest/download/pluginmaster.json)，刷新并重新安装正式版。按需恢复此前的配置备份。切换安装地址或降级时需要重新安装，不能只改下载链接。

## 维护和反馈

- [构建参数、职业清单、发布验证和本地复现](docs/maintainer.md)
- 反馈时附上测试标签、职业、插件版本、发生时间、场景、预期和实际行为。日志仅在确认内容后私发给邀请者。
- 原 `AEAssist-Samurai-Preview` 已原地改名。[旧 1.4.2 外部包](docs/legacy-acr.md) 和 [1.7.0.3 武士整包](https://github.com/leahana/AEAssist-Preview/tree/host-preview) 冻结保留，旧源不会自动加入通用测试。
- 源码授权及再分发说明见 [LICENSE](LICENSE)。

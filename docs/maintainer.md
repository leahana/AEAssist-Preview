# 从提交到预览渠道

## 发起测试

在 [Build preview](https://github.com/leahana/AEAssist-Preview/actions/workflows/build-preview.yml) 选择 **Run workflow**。最上面的工作流分支保持 `main`。下面的 `ref` 才是 AE 源码分支。仅构建是默认行为，结果在运行页面保存 7 天。勾选 `share` 会在本仓库另建一次公开的预发布，适合发给测试者，无需登录即可下载。仓库为公开仓库，未勾选分享也不要放隐私内容。

| 测试场景 | source | ref | mode | jobs | target |
|---|---|---|---|---|---|
| 自己分支上的武士 | leahana | main 或已推送分支 | acr | SamuraiAI | latest |
| 上游正式标签的两个职业 | upstream | latest | acr | SamuraiAI,MachinistAI | latest |
| 上游刚合入的界面调整 | upstream | main | host | 忽略 | 忽略 |
| 复现某一版宿主 | leahana 或 upstream | 对应提交的完整 SHA | host | 忽略 | 忽略 |
| 给某个预览宿主换独立职业 | leahana 或 upstream | 目标职业源码分支 | acr | BardAI | 已发布的整包标签 `preview-运行ID-尝试次数` |

- `latest` 用于上游正式 Release。`main` 可能还有未发布改动。`ref` 也可使用真实 Tag。只从指定的两个仓库读取，先解析提交再构建。本地未提交改动不会进入 Actions。
- `target` 是测试者实际安装的宿主。正式标签必须仍有可下载的 `AEAssist4.zip`。旧 Release 被上游清理后，可先用源码构建同源整包，再针对这个预览标签构建职业。若新职业依赖目标版本没有的 API，使用配套整包。
- `jobs` 填职业目录名，用逗号分隔。按选定提交的 `acr/src/AEAssist.ACR.*` 实际工程校验。当前可用名称如下。

```text
AstrologianAI, BardAI, BaseClassAI, BeastmasterAI, BlackMageAI, BlueMageAI
DancerAI, DarkKnightAI, DragoonAI, GunbreakerAI, MachinistAI, MonkAI
NinjaAI, PaladinAI, PictomancerAI, ReaperAI, RedMageAI, SageAI
SamuraiAI, ScholarAI, SummonerAI, ViperAI, WarriorAI, WhiteMageAI
```

## 快速复用

以下是首轮验收的实例，具体版本固定在各自的发布页。之后的固定源版本请看 [channels/index.json](https://github.com/leahana/AEAssist-Preview/blob/channels/index.json)。

| 任务 | 参数 | 结果 |
|---|---|---|
| 主仓独立武士和机工士，搭配上游正式版 | `leahana` · `main` · `acr` · `SamuraiAI,MachinistAI` · `v1.8.4` | [仅适用 1.8.4.0](https://github.com/leahana/AEAssist-Preview/releases/tag/preview-52961400164-1) |
| 上游底层、界面和全部内置职业 | `upstream` · `0e88b71a6c8bcd95e56f50fe1b3870091381561c` · `host` | [整包 1.8.4.51](https://github.com/leahana/AEAssist-Preview/releases/tag/preview-52961399408-1) |
| 主仓独立武士，搭配上一行的预览宿主 | `leahana` · `main` · `acr` · `SamuraiAI` · `preview-52961399408-1` | [配套 1.8.4.51 的构建记录](https://github.com/leahana/AEAssist-Preview/actions/runs/52962140093)，仅构建，未创建预发布 |

也可用已登录的 GitHub CLI 在任意目录执行。下列两条命令任选一条，默认只构建。需要单次链接时把 `share=false` 改为 `share=true`。

```powershell
# 主仓的两个职业，针对最新上游正式版
gh workflow run build-preview.yml -R leahana/AEAssist-Preview --ref main -f source=leahana -f ref=main -f mode=acr -f "jobs=SamuraiAI,MachinistAI" -f target=latest -f share=false

# 上游最新主分支整包
gh workflow run build-preview.yml -R leahana/AEAssist-Preview --ref main -f source=upstream -f ref=main -f mode=host -f share=false
```

## 分享与固定渠道

1. 首轮用 `share` 生成单次预发布。标签格式为 `preview-<GitHub run ID>-<run attempt>`。把发布页发给测试者，按页面说明使用职业助手的 `-Tag` 或整包的固定版本链接。发布 Tag 指向构建脚本提交，AE 来源提交见 `build.json`。
2. 验收后，在 [Promote preview](https://github.com/leahana/AEAssist-Preview/actions/workflows/promote-preview.yml) 输入标签。默认仅预演，核对变更路径后取消 `dry_run` 再执行。脚本会以成功运行的 `Share / SHA256` 作业名校验 `build.json`，并逐项比对附件。早期构建改用 Actions 原始归档核验，过期后需重新构建。公开分享和更新固定源都由仓库所有者手动触发。
3. 复查 [channels/index.json](https://github.com/leahana/AEAssist-Preview/blob/channels/index.json) 及运行摘要。整包只更新 `host/pluginmaster.json`，职业只更新 `acr/<四段宿主版本>/<职业>.json`，本次所有变更一次提交。缓存刷新前旧地址可能短暂返回上次的清单。
4. 旧任务不能覆盖新任务。升级时版本的前三段取源码的 `version.json`，第四段是构建工作流序号乘 10 再加本次尝试次数。第 10 次重试前请新建一次运行，序号达到上限前需调整版本策略。

**分享失败时**，先检查该次运行和 Releases 中是否已有同名预发布或草稿。如果创建 Release 返回 `HTTP 403`，检查分享任务是否有 `Contents: write`，以及运行期间测试仓的工作流文件是否改变。首轮验收时工作流有更新，从最新 `main` 重新发起 **Build preview** 后分享成功，无需扩大权限。复现相同的 AE 代码时，`ref` 填原 `build.json` 中的 `plan.sourceSha`，独立包再填原 `plan.target.tag`。不要只重跑失败的发布作业，每次尝试的标签和校验记录必须匹配。

**撤回和清理**。需切回上一职业包时，按索引的 `previous` 标签单独安装，或执行助手的 `Restore`。想让整个渠道退回旧逻辑，重新构建旧 SHA，校验后再推广。整包跨基线降级被禁止，可分享单次链接并保留配置重装。运行 `python -X utf8 scripts/distribution.py cleanup-preview` 只列出待人工复核的旧版，不会删除文件。请同时确认没有人在使用单次链接。

## 构建检查

- Windows x64、.NET 10、Python 3.11+、Node 24、PowerShell 7、7-Zip 与 GitHub CLI。默认由所选源码的 `tools/setup-dalamud-dev.mjs` 下载锁定版本的国服 Dalamud，更新时一起核对 `scripts/common.py` 的版本与哈希。
- 自动检查包括目标宿主编译兼容性、实际 DLL 和清单版本、职业目录、整包 Pack v1/v2 索引、逐包与合并加载、激活和虚拟帧推进。通过这些检查仍需在实际客户端验收操作和战斗表现。
- 构建在临时干净副本中进行，不向两个 AE 仓库写入。仅对匹配旧快照的 1.7.0 模拟器测试替身补 `ContentId`，本地离屏测试沿用上游的先滚动再检查第五张卡片。不会把兼容测试文件写进插件包。
- 发布任务与源码构建隔离，仅发布任务可写入预发布。上传前验证文件清单，核对草稿附件摘要后再公开，随后重新下载校验。固定源另由 Promote 更新。不要直接运行 AE 的正式发布脚本。
- 整包只含插件、职业与官方内容包。独立 Studio 工具需单独验证，预览渠道不会替换其默认的上游下载逻辑。

## 本地复现

在本仓库根目录执行。使用干净且已检出指定提交的本地 AE 副本。示例中的 `$source`、`$runtime` 分别代表职业来源和目标宿主标签的本地目录，指向同一提交时可省略 `--runtime`。独立模式需要 `gh` 读取发布记录。没有本地 SDK 时省略 `--sdk`，改用默认锁定版本。

```powershell
$source = 'D:\Source\AEAssist'
$runtime = 'D:\Source\AEAssist-v1.8.4'
$sdk = "$env:APPDATA\XIVLauncherCN\addon\Hooks\dev"
python -X utf8 scripts/build.py --source $source --origin leahana --mode acr --jobs SamuraiAI,MachinistAI --target v1.8.4 --runtime $runtime --sdk $sdk --out dist/acr
python -X utf8 scripts/build.py --source $source --origin leahana --mode host --sdk $sdk --ui-report artifacts/ui --out dist/host
python -X utf8 scripts/verify.py dist/host
```

本地模式不会发布或更新渠道。输出目录必须尚不存在。`--ui-report` 启用 OpenGL 3.3 离屏主窗口测试，报告保存在指定目录。

## 直接复测云端整包的 UI

将可信预发布的全部附件放进同一个新目录，或下载并解压 Actions 的整包产物。保留其中的 `AEAssist4.zip` 不解压。下例从预发布下载，`$source` 指向已检出 `build.json` 内 `plan.sourceSha` 的 AE 本地副本，运行前先核对来源。

```powershell
gh release download preview-52961399408-1 -R leahana/AEAssist-Preview -D dist/review
python -X utf8 tests/ui.py dist/review --source $source --suite host --out artifacts/review-host
python -X utf8 tests/ui.py dist/review --source $source --suite combat --out artifacts/review-combat
```

`--source` 在临时目录编译对应的模拟器，保留旧版模拟器需要的兼容处理。实际运行用下载包里的宿主 DLL、界面 DLL 和内置职业。默认获取锁定的 Dalamud 依赖。已有本地依赖时可加 `--sdk $sdk`，若哈希与构建记录不同会提示。输出的 `report.html` 含截图和检查结果。

如已有同一提交编出的、适配当前测试的模拟器，可直接传 `--simulator` 跳过编译。该方式沿用现成模拟器的测试逻辑，复测旧版时建议使用 `--source`。

```powershell
python -X utf8 tests/ui.py dist/host --simulator "$source\Output\Release\Simulator" --suite combat --out artifacts/combat
```

## 工具回归检查

```powershell
python -X utf8 -m unittest discover -s tests -p 'test_*.py'
powershell -NoProfile -ExecutionPolicy Bypass -File tests/installer.ps1
pwsh -NoProfile -File tests/installer.ps1
```

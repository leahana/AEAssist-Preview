# AEAssist4 机工士测试版 1.7.0.2

在 1.7.0.1 卡顿测试版上加入[机工士 PR #318](https://github.com/AEAssistDev/AEAssist/pull/318) 的改动，使用提交 `b34a1ec30`。保留切换职业、进出副本和打开「副本流程」时减少重复校验的修复。首次加载仍可能短暂停顿。

## 安装与更新

已经订阅 1.7.0.1 测试源的朋友，脱战后在 `/xlplugins` 刷新，选择「AEAssist4 · 机工士测试版」并更新到 **1.7.0.2**。机工士已随插件打包，无需另加职业包订阅。

首次使用请按以下步骤操作。

1. 脱战后停用 AE，备份插件配置。测试版和正式版共用插件标识 `AEAssist4`，请暂时停用正式源，避免同时启用两份插件。
2. 输入 `/xlsettings`，进入「实验性 → 自定义插件库」，添加下方地址并保存。
3. 输入 `/xlplugins`，刷新后选择「AEAssist4 · 机工士测试版」，确认版本为 **1.7.0.2** 再安装。

```text
https://raw.githubusercontent.com/leahana/AEAssist-Samurai-Preview/host-preview/pluginmaster.json
```

测试结束后，停用测试版和测试源，恢复正式源。若正式版版本号较低，可能需要保留设置后重新安装正式版。请勿删除插件配置目录。

## 复测

- 切到机工士，确认使用包内的 `MachinistAI`。在木桩或熟悉的副本里观察满热后超荷是否及时使用，下一次野火能否正常接上超荷。
- 留意转场前后是否有足够的热量打野火，以及钻头满层后是否仍长时间等待。
- 复测卡顿时，请分开记录首次加载和后续切职业、进出副本、反复打开「副本流程」时的停顿。
- 若发现问题，请把发生时间、场景和具体表现私下反馈给邀请人。不要公开上传日志。

[固定版本下载](https://raw.githubusercontent.com/leahana/AEAssist-Samurai-Preview/b231d70caa867981136f6c357259c9eb2c68fcd5/AEAssist4.zip) · [许可说明](LICENSE)

SHA-256

```text
b9e1db078e8cee109eb492749260fe84b950197862cd17bb21e8a1c4f83cee5f
```

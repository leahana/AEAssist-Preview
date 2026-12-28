# AEAssist4 卡顿测试版 1.7.0.1

这是基于 1.7.0 的独立宿主测试版，供复测切换职业、进出副本、加载时间轴及打开「副本流程」时的停顿。它和正式版共用插件标识 `AEAssist4`。本分支独立于武士外部 ACR 测试源，更新职业包不会更新宿主。

## 安装

1. 脱战后停用 AE，先备份插件配置。暂时停用原 AE 插件库，避免同名来源混淆。
2. 输入 `/xlsettings`，进入「实验性 → 自定义插件库」。添加下方地址并保存。
3. 输入 `/xlplugins`，刷新后选择「AEAssist4 · 卡顿测试版」。确认版本为 **1.7.0.1** 再安装或更新。若仍显示正式来源，先检查来源设置。不要同时启用两份插件。
4. 测试结束后停用测试版、禁用这个测试源并恢复正式源。若正式版版本号较低，可能需要保留设置后重新安装正式版。请勿删除插件配置目录。

```text
https://raw.githubusercontent.com/leahana/AEAssist-Samurai-Preview/host-preview/pluginmaster.json
```

## 复测

- 首次启用仍可能等待几秒，请把这一次单独记录。
- 载入完成后，在安全区域来回切换职业两三次，观察是否每次仍卡约三秒。
- 打开「副本流程」，切到其他页面再打开。方便时再进出一次熟悉的副本，分别记录首次和后续的停顿。
- 无需开战或启动自动流程。如仍有卡顿，请把发生时间、区域、切换的职业和大致时长私下反馈给邀请人。不要公开上传日志。

[固定版本下载](https://raw.githubusercontent.com/leahana/AEAssist-Samurai-Preview/7a964290dd9c5519a47c2dd0a5f8163c2fce8f55/AEAssist4.zip) · [许可说明](LICENSE)

SHA-256

```text
888b414b16cb2e67003d9a85f80bf4ddedbbf52d4f959bfa64c0bdc2ed3c250b
```

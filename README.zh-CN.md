# Muse Gadget · Home Assistant 加载项

[English](./README.md) | 简体中文

[![在 Home Assistant 中添加 Muse Gadget 仓库](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FDeemoTong%2Fhomeassistant-addon-muse-gadget)

**让 Muse 成为你的个人家庭助理。** 打开 Muse App，就能问家里现在是什么状态、按房间控制设备，或启动你设好的睡前场景。家里有事时，Home Assistant 也能把提醒发到同一个 Muse 聊天里。

加载项把 Muse 接入你已经在 Home Assistant 里配置好的房间、设备、场景和自动化。你怎么布置家、平时怎么用它，就可以怎么打造自己的 Muse。

## 和 Muse 一起过一天

| 场景 | 你可以这样用 |
| --- | --- |
| 早上起床 | 问「卧室现在多少度？」或「家里昨晚用了多少电？」 |
| 下班到家 | 对 Muse 说「打开玄关灯，启动晚餐场景」。 |
| 出门在外 | 用 HA 自动化设好提醒。洗衣结束或车库门开太久时，消息会发到 Muse 聊天。 |
| 临睡前 | 说「今晚 11 点关掉客厅的灯」，HA 会在指定时间执行这次操作。 |

## 功能一览

- **按房间查状态、控设备。** 按区域找设备、搜索实体、查实时状态和历史记录，也可以运行场景、脚本或调用 HA 服务。能执行哪些操作取决于加载项配置。
- **在对话里安排自动化。** 可以让 Muse 查看、新建或修改 HA 自动化，也可以安排和取消一次性任务。规则保存在 HA 里，关掉聊天后仍可按条件运行。
- **让家里主动联系你。** HA 自动化可通过经过鉴权的 `/notify` 接口或 `muse-notify` 向 Muse 发消息。用你自己的传感器和触发条件来决定什么时候提醒。
- **问家里的能源情况。** HA 配有对应实体时，可以查询用电功率、太阳能发电和电池状态。
- **在 HAOS 后台保持连接。** 加载项随 HAOS 启动，重启或更新后继续沿用配对，默认通过 Supervisor 访问 HA API。蓝牙用于首次配对。 [加载项详细说明](./muse-gadget/README.md)

加载项还支持实体注册表管理、HA 状态检查和备份。 [完整更新日志](./muse-gadget/CHANGELOG.md)

## 安装

需要能安装应用的 **Home Assistant OS**、已登录的手机 Muse App，以及从 [Muse SDK Tokens](https://gadgets.muse.ai/settings/sdk-tokens) 生成的 SDK token。首次配对需要支持低功耗蓝牙（BLE）的设备。

1. 点击上方按钮添加仓库，或打开 HA **设置 → 应用（加载项）→ 应用商店 → 右上角 ⋮ → 仓库**，添加以下地址。

   ```text
   https://github.com/DeemoTong/homeassistant-addon-muse-gadget
   ```

2. 在商店找到 **Muse Gadget** 并安装。
3. 打开加载项的 **配置**，填写 `sdk_token` 并保存。默认通过 Supervisor 访问 Home Assistant API，一般无需设置 `ha_token`。

## 首次配对

### HA 主机有蓝牙

1. 启动加载项，在 **日志** 中等待配对窗口打开，并记下显示的 `MuseGadgetXXXXXX` 设备名。
2. 在手机 Muse App 打开 **Settings → Devices → Developer mode**，然后点右上角 **+ Add Device**。
3. 选择与日志一致的设备名，点 **Continue → Pair**。如果 App 要求选择 Wi-Fi，选它显示的网络。

### HA 主机没有蓝牙

1. 在另一台支持 BLE 的 Linux 设备上按 [Muse Linux SDK 配对指南](https://github.com/facebookincubator/muse-gadget-sdk/blob/main/linux/README.md#set-it-up-with-muse) 完成配对。
2. 在 HA 加载项的 **配置** 中，把该设备 `/var/lib/musegadget/identity.json` 和 `pairing.json` 的完整内容分别填入 `identity_json` 和 `pairing_json`。两份文件须来自同一个已配对的设备。
3. 停止临时设备上的 Muse Gadget 服务，然后保存 HA 配置并启动加载项。加载项会在对应状态文件尚不存在时导入它们。

> [!IMPORTANT]
> SDK token、`identity.json` 和 `pairing.json` 都是凭据。请只在本地配置中填写，提交 Issue 或分享日志时请先脱敏。

### 确认连接

日志出现 `Noise session established` 和 `registered with the Muse` 时，设备已注册。回到 Muse 聊天确认欢迎消息，再试一句“列出客厅的设备”。

## 配置与更新

- `allowed_domains`、`blocked_domains` 和 `blocked_services` 用于限定可调用的 HA 服务。可在加载项配置页查看当前值。
- 从本仓库安装的加载项可在 HA 应用商店检查更新，再通过加载项页面执行更新。配对状态保存在加载项的持久化数据中。
- 查看 [英文加载项文档](./muse-gadget/README.md) 了解通知接口和更多使用示例。

## 常见问题

**手机找不到设备** · 确认 Muse App 已启用 Developer mode、已获蓝牙权限，且加载项日志显示配对窗口仍开放。如果 HAOS 运行在虚拟机里，检查虚拟机内能否识别蓝牙适配器。

**导入后无法注册** · 确认 `identity_json` 和 `pairing_json` 来自同一次配对，并检查加载项日志中的导入及注册状态。

## 更新日志

- [更新日志](./muse-gadget/CHANGELOG.md)
- [v1.3.2 源码](https://github.com/DeemoTong/homeassistant-addon-muse-gadget/tree/v1.3.2)

## 致谢与许可

由 DeemoTong 维护，基于 [Josh Archer 的 Muse Gadget 加载项](https://github.com/Josh-Archer/homeassistant-addon-muse-gadget) 开发，使用 [Muse Gadget SDK](https://github.com/facebookincubator/muse-gadget-sdk)。项目采用 [Apache-2.0 许可证](./LICENSE)。

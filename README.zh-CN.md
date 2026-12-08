# Muse Gadget · Home Assistant 加载项

[English](./README.md) · **简体中文**

把 Home Assistant 接入 Meta Muse，在 Muse 聊天中查询设备状态、按房间控制家电、查看家庭用电，或接收 Home Assistant 自动化发出的通知。

本项目由 DeemoTong 独立维护，基于 [Josh Archer 的 Muse Gadget 加载项](https://github.com/Josh-Archer/homeassistant-addon-muse-gadget) 开发，使用开源的 [Muse Gadget SDK](https://github.com/facebookincubator/muse-gadget-sdk)。

[![在 Home Assistant 中添加 Muse Gadget 仓库](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FDeemoTong%2Fhomeassistant-addon-muse-gadget)

## 功能

| 功能 | 在 Muse 中可以这样问 |
| --- | --- |
| 查询实体状态和历史记录 | “客厅现在多少度？” “过去 24 小时的温度有什么变化？” |
| 按房间控制设备、运行场景 | “关掉客厅的灯。” “打开晚餐场景。” |
| 查询家庭能源数据 | “今天太阳能发了多少电？” |
| 安排一次性操作 | “今晚 11 点关闭客厅的灯。” |

连接成功后，Muse 会发出欢迎消息并报告发现的实体。Home Assistant 自动化也可以通过经过鉴权的 `/notify` 接口或 `muse-notify` 把消息发送到 Muse 聊天。可用功能取决于你的 HA 实体和加载项配置。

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

## 更新日志与许可

- [更新日志](./muse-gadget/CHANGELOG.md)
- [v1.3.2 源码](https://github.com/DeemoTong/homeassistant-addon-muse-gadget/tree/v1.3.2)
- [Apache-2.0 许可证](./LICENSE)

# Home Assistant Add-ons: Meta Muse Gadget

English | [简体中文](./README.zh-CN.md)

[![Add the Muse Gadget repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FDeemoTong%2Fhomeassistant-addon-muse-gadget)

This repository provides Home Assistant OS add-ons for integrating **Meta Muse** personal AI agents with Home Assistant using the open-source **[Muse Gadget SDK](https://github.com/facebookincubator/muse-gadget-sdk)**.

---

## Add-ons in this Repository

| Add-on | Description |
|---|---|
| **[Muse Gadget](./muse-gadget)** | Connects Home Assistant directly to your Meta Muse agent with automatic chat priming, native tool calling, and 24/7 background persistence. |

---

## Key Features

- **Automatic Chat Welcome Announcement:** Automatically introduces Home Assistant into your Meta Muse mobile chat upon connecting, priming Muse's LLM with your room and entity counts.
- **Native Smart Home Tool Calling:** Exposes typed tools (`homeassistant.call_service`, `homeassistant.get_state`, `homeassistant.list_states`, `homeassistant.list_areas`, `homeassistant.get_area_devices`, `homeassistant.get_energy`, `homeassistant.notify_muse`, `homeassistant.render_template`, `homeassistant.get_history`, `homeassistant.search_entities`) directly to your Muse agent in the cloud.
- **Area & Room Intelligence:** Query rooms, inspect devices by area, and control entire rooms in a single command (*"Turn off all lights in the living room"*).
- **Proactive Push Notifications (`notify.muse`):** Allows Home Assistant automations to send proactive natural-language updates straight to Meta Muse chat via local HTTP webhook (`POST /notify` on port 8099) or CLI (`muse-notify`).
- **Energy & Power Telemetry:** Real-time visibility into home power draw, solar production, and battery levels.
- **Smart Entity Pagination:** Domain and area filtering with pagination handles 500+ entities safely within the 96 KiB Noise frame limit.
- **Zero-Setup Authentication:** Uses the Home Assistant Supervisor API proxy (`homeassistant_api: true`) to automatically authenticate without needing manual long-lived access tokens.
- **24/7 Persistence:**
  - Bluetooth LE is only needed for the 1-minute initial pairing.
  - Device credentials and keys are saved in `/data/pairing.json`, surviving reboots, container updates, and HAOS upgrades.
  - Background token rotation every 3 hours prevents session expiry.
  - Auto-start on boot (`boot: auto`).
- **Built-in BlueZ AutoPair Agent:** Automatically authorizes iOS SMP Bluetooth pairing requests ("Pair with MuseGadget") to prevent setup drops.

---

## Installation

### In Home Assistant (Recommended)

Use the badge above to open the repository dialog with the URL filled in. To add the repository manually, follow steps 1–5 below.

1. Open your Home Assistant instance.
2. Navigate to **Settings > Apps (or Add-ons) > App store**.
3. In the top-right corner, click the three dots (`⋮`) and select **Repositories**.
4. Add the URL of this repository:
   ```text
   https://github.com/DeemoTong/homeassistant-addon-muse-gadget
   ```
5. Click **Add**, then close the dialog.
6. Find **Muse Gadget** in the store and click **Install**.
7. Enter your Muse SDK token from [gadgets.muse.ai/settings/sdk-tokens](https://gadgets.muse.ai/settings/sdk-tokens) in the Configuration tab.
8. Click **Start** and follow the pairing steps in the add-on log tab.

---

## Roadmap & Community

- 📝 **[Changelog](./muse-gadget/CHANGELOG.md)**: Release notes and version history.
- 🗺️ **[Development Roadmap](./ROADMAP.md)**: Explore upcoming features and milestones (Area awareness, `notify.muse`, Lovelace card).
- 💬 **[GitHub Discussions](https://github.com/Josh-Archer/homeassistant-addon-muse-gadget/discussions)**: Share ideas, use cases, and feedback.
- 🐛 **[Issue Tracker](https://github.com/Josh-Archer/homeassistant-addon-muse-gadget/issues)**: Report bugs and track feature progress.

---

## Credits and license

Maintained by DeemoTong and based on [Josh Archer’s original Muse Gadget add-on](https://github.com/Josh-Archer/homeassistant-addon-muse-gadget). Distributed under the [Apache License 2.0](./LICENSE).


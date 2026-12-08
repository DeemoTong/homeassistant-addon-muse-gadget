# Home Assistant Add-ons: Meta Muse Gadget

English | [简体中文](./README.zh-CN.md)

[![Add the Muse Gadget repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FDeemoTong%2Fhomeassistant-addon-muse-gadget)

**Make Muse your personal home assistant.** Open the Muse app to turn off the living-room lights, check whether the house is drawing power from the grid, or run your bedtime scene. When something happens at home, a Home Assistant automation can send the news straight to that same Muse chat.

The add-on connects Meta Muse to the rooms, devices, scenes, and automations you already have in Home Assistant. The way you organize your home and the routines you build in HA shape what your Muse can do for you. [Muse Gadget SDK](https://github.com/facebookincubator/muse-gadget-sdk)

## A day with Muse

| When | What you can do |
| --- | --- |
| In the morning | Ask “What’s the temperature in the bedroom?” or “How much did the house use overnight?” |
| When you get home | Say “Turn on the entryway lights and run the dinner scene.” |
| While you’re out | Set up HA to message you in Muse when the washer finishes or the garage door stays open. |
| Before bed | Ask “Turn off the living-room lights at 11 tonight.” HA runs the one-time automation at the scheduled time. |

## What the add-on can do

- **Find and control devices by room.** Browse areas, search for entities, check live state or history, run scenes and scripts, and call Home Assistant services. Available actions follow your add-on configuration.
- **Build routines in conversation.** Ask Muse to inspect, create, or edit HA automations, or schedule and cancel a one-time action. HA saves the resulting automation, so it can run when the chat is closed.
- **Get notified when something happens at home.** Configure a Home Assistant automation to send a message to Muse via the authenticated `/notify` webhook or `muse-notify`. Use your own sensors and triggers for reminders and alerts.
- **Make sense of your energy use.** Ask about power draw, solar generation, and battery state when the relevant entities are configured in HA.
- **Stay connected in the background.** The add-on starts with HAOS, keeps its pairing across restarts and updates, and uses the Supervisor proxy for HA API access by default. Bluetooth is used for initial pairing. [Add-on documentation](./muse-gadget/README.md)

The add-on also supports entity registry management, HA status checks, and backups. [Full changelog](./muse-gadget/CHANGELOG.md)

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


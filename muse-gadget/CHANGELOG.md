# Changelog

<!-- Modified in the DeemoTong v1.3.2 fork of Josh Archer's Muse Gadget add-on. -->

## 1.3.2 (fork)

- **Fix**: `schedule_once` generated a time trigger with a full ISO datetime in `at`, which Home Assistant rejects (HTTP 400: the time trigger only accepts `HH:MM[:SS]`, an `input_datetime`/`sensor` entity, or a limited template). The one-shot automation now triggers at the target's local time of day (`HH:MM:SS` in HA's time zone) with a template condition pinning the calendar date, so same-day, cross-midnight and multi-day schedules all fire at second precision. Schedule times that have already passed are rejected with an explicit error.

## 1.3.1 (fork)

- **Pairing import fix**: new `identity_json` option. Device tokens in `pairing.json` are minted for a specific node identity, so a pairing produced on another machine must be imported together with that machine's `identity.json`; importing `pairing.json` alone can fail registration. Both files are written mode 0600 and never overwrite existing state. A warning is logged when only one of the two options is set.

## 1.3.0 (fork)

- **Security**:
  - Closed the SDK default command surface: `system.run`, `file.read` and `file.write` are removed and unknown commands are refused instead of falling back to the SDK executor. Only `homeassistant.*` tools (plus read-only `device.health`) remain.
  - `sdk_token` is now a password-type option; the generated notify token is no longer printed to the log; imported `pairing.json` is written with mode 0600.
  - `shell_command` and `rest_command` are blocked by default in `call_service` scoping.
- **New tools**:
  - Automation management: `list_automations`, `get_automation`, `set_automation` (with read-back and check_config), `delete_automation` (requires `confirmed=true`).
  - One-shot scheduling: `schedule_once`, `list_scheduled`, `cancel_scheduled`.
  - `restart_core` (requires `confirmed=true`, polls until the API recovers) and `get_status` (version, check_config, error-log tail).
  - Entity registry over WebSocket: `list_entity_registry`, `update_entity` (rename, area, disable/enable).
  - Supervisor: `host_reboot`, `create_backup` (both require `confirmed=true`), `list_backups`. Requires the new `hassio_api`/`hassio_role: manager` permissions.

## 1.2.1

- **Security**:
  - The image is now built on Debian 13, whose OpenSSL 3.5 offers the hybrid post-quantum key exchange X25519MLKEM768 first for the Muse SDK's connection to api.muse.ai. Python moves from 3.11 to 3.13.

## 1.2.0

- **Fixes**:
  - Room-level `homeassistant.call_service` no longer sends a `target` object. Home Assistant's REST API only accepts `area_id` / `entity_id` / `device_id` at the top level of the service data and rejected the old payload with HTTP 400.
  - `ha-ctl call` no longer appends a stray `}` to the JSON argument, and `ha-ctl notify` now escapes the message properly.
  - `GET /health` reports the real add-on version instead of a hardcoded `1.1.0`.
  - The welcome announcement no longer blocks the event loop while querying Home Assistant.
  - When the pairing window times out, the add-on now actually reopens it instead of exiting.
  - A partial room name that matches several areas (e.g. "bedroom") now returns an error listing the candidates instead of acting on the first match.
  - `homeassistant.get_energy` classifies sensors by device class and unit only; humidity sensors and sensors with words like "current" in their ID are no longer reported as energy data.
- **Security (action required for existing `rest_command` users)**:
  - `POST /notify` now requires `Authorization: Bearer <token>` (or `X-Muse-Token`) from callers outside the add-on container. Set the new `notify_token` option, or copy the generated token from the add-on log. See the README for the updated `rest_command`.
  - New `blocked_domains` (default `lock`, `alarm_control_panel`, `hassio`), `blocked_services` (default `homeassistant.stop`, `homeassistant.restart`) and `allowed_domains` options scope what Muse can control. Locks and alarm panels are now blocked unless you remove them from `blocked_domains`.
- **New tools**:
  - `homeassistant.get_history`: recent state changes for an entity (up to 7 days).
  - `homeassistant.search_entities`: fuzzy entity lookup by name, ID and room, returning ranked candidates.
- **Build**:
  - The Muse Gadget SDK is pinned to a specific commit (`MUSE_SDK_REF` build arg).

## 1.2.0

- **Fixes**:
  - Room-level `homeassistant.call_service` no longer sends a `target` object. Home Assistant's REST API only accepts `area_id` / `entity_id` / `device_id` at the top level of the service data and rejected the old payload with HTTP 400.
  - `ha-ctl call` no longer appends a stray `}` to the JSON argument, and `ha-ctl notify` now escapes the message properly.
  - `GET /health` reports the real add-on version instead of a hardcoded `1.1.0`.
  - The welcome announcement no longer blocks the event loop while querying Home Assistant.
  - When the pairing window times out, the add-on now actually reopens it instead of exiting.
  - A partial room name that matches several areas (e.g. "bedroom") now returns an error listing the candidates instead of acting on the first match.
  - `homeassistant.get_energy` classifies sensors by device class and unit only; humidity sensors and sensors with words like "current" in their ID are no longer reported as energy data.
- **Security (action required for existing `rest_command` users)**:
  - `POST /notify` now requires `Authorization: Bearer <token>` (or `X-Muse-Token`) from callers outside the add-on container. Set the new `notify_token` option, or copy the generated token from the add-on log. See the README for the updated `rest_command`.
  - New `blocked_domains` (default `lock`, `alarm_control_panel`, `hassio`), `blocked_services` (default `homeassistant.stop`, `homeassistant.restart`) and `allowed_domains` options scope what Muse can control. Locks and alarm panels are now blocked unless you remove them from `blocked_domains`.
- **New tools**:
  - `homeassistant.get_history`: recent state changes for an entity (up to 7 days).
  - `homeassistant.search_entities`: fuzzy entity lookup by name, ID and room, returning ranked candidates.
- **Build**:
  - The Muse Gadget SDK is pinned to a specific commit (`MUSE_SDK_REF` build arg).

## 1.1.2

- **Content-Type Aware API Response Decoding**:
  - Updated `ha_api_call` to determine decoding behavior from the response `Content-Type` header instead of unconditionally parsing all responses with `json.loads()` ([#6](https://github.com/Josh-Archer/homeassistant-addon-muse-gadget/pull/6), closes [#4](https://github.com/Josh-Archer/homeassistant-addon-muse-gadget/issues/4)).
  - Plain-text responses from the Home Assistant `/api/template` endpoint (`text/plain`) are now returned directly as strings. This fixes errors where common template output strings such as `"on"`, `"off"`, or arbitrary prose threw `json.decoder.JSONDecodeError` (`Failed to connect to Home Assistant: Expecting value...`), and numeric template results (such as `"23.5"`) were improperly coerced into floats.
  - Added graceful fallback: if a response has a JSON `Content-Type` but contains malformed/invalid JSON, a warning is logged and raw text is returned rather than raising an unhandled exception.
  - Preserved explicit JSON decoding in `get_areas_registry` (which intentionally renders JSON via Jinja templates for area discovery).
  - Added comprehensive test suite (`TestHaApiCallDecoding`) testing plain-text templates, standard JSON endpoints, invalid JSON fallback, HTTP error propagation, area discovery decoding, and empty bodies.

## 1.1.1

- **Template Endpoint Plain-Text Handling**:
  - Initial fix to prevent `ha_api_call` from parsing Home Assistant template endpoint responses as JSON, returning raw response text ([#5](https://github.com/Josh-Archer/homeassistant-addon-muse-gadget/pull/5)).

## 1.1.0

- **Area & Room Intelligence**:
  - Added `homeassistant.list_areas`: Lists all rooms/areas in Home Assistant with area IDs, friendly names, and entity counts.
  - Added `homeassistant.get_area_devices`: Returns all entities in a room, their domains, device classes, and current states.
  - Room-level service targeting: `homeassistant.call_service` now supports `area_id` and `target: {"area_id": ...}` for commanding entire rooms (e.g. "turn off the living room lights").
- **Smart Entity Summaries & Pagination (Large Homes)**:
  - Added `area` filter to `homeassistant.list_states`.
  - Added pagination controls (`limit` 1-100, `offset`, `total`, `has_more`) to `homeassistant.list_states` to safely handle installations with 500+ entities without exceeding the 96 KiB Noise frame limit.
- **Proactive Notifications (`notify.muse`)**:
  - Added built-in lightweight async HTTP webhook on port 8099 (`POST /notify` and `GET /health`), allowing Home Assistant automations and scripts to push messages directly to your Meta Muse chat.
  - Added `homeassistant.notify_muse` tool for conversational notifications.
  - Added `muse-notify` CLI helper script inside the add-on container.
  - Added `ha-ctl areas` and `ha-ctl notify` helper commands.
- **Device Energy & Power Telemetry**:
  - Added `homeassistant.get_energy`: Queries Home Assistant Energy Dashboard and power/solar/battery telemetry.
- **Enriched Welcome Announcement**:
  - The automatic connection announcement now includes room counts in addition to total entity and domain counts.

## 1.0.4

- Added Automatic Meta Muse Chat Welcome Announcement: upon connecting and registering, the add-on sends an introductory message to your Meta Muse chat with your entity counts and capabilities, priming Muse's LLM context so it immediately knows how to control your smart home.
- Made Home Assistant URL and token evaluation dynamic per API request to prevent empty token caching.

## 1.0.3

- Added BlueZ `AutoPairAgent` (`org.bluez.Agent1` with `NoInputNoOutput` capability) to automatically authorize and confirm iOS system Bluetooth pairing requests ("Pair with MuseGadget").
- Prevents BlueZ connection teardowns when the user taps "Pair" on the iOS Bluetooth pairing dialog.
- Clean Agent registration and teardown on BlueZ D-Bus manager.

## 1.0.2

- Added Step-by-Step Pairing HUD with real-time stage logging and human-readable progress markers.
- Added Connection Forensics: logs connection duration, last active stage, and precise drop diagnostics (e.g. Home Assistant Bluetooth scanner collision vs signal drops).
- Added Direct Pairing Import: supports pasting `pairing.json` into Add-on Configuration as a bulletproof alternative to BLE pairing.
- Fixed BlueZ lifecycle runner: keeps Pairable, Discoverable, and Powered flags active without upstream overrides.
- Added Reconnection Watcher: logs 60s grace period countdown and seamless resumption on phone reconnect.
- Enhanced BlueZ Adapter status and MTU negotiation reporting.

## 1.0.1

- Fixed BLE connection dropping on iOS and Android during pairing sheet display.
- Enabled Pairable and Discoverable on BlueZ adapter to satisfy iOS CoreBluetooth SMP requirements.
- Automatically marks connected phones as Trusted in BlueZ to prevent connection teardowns.
- Clamped ATT MTU to 256 bytes to prevent attribute length exceptions.
- Added 60-second reconnection grace period so temporary BLE disconnects don't wipe confirmed pairing sessions.
- Paced BLE packet notifications to prevent controller buffer drops.

## 1.0.0

- Initial release of the Home Assistant Muse Gadget Add-on.
- Integrated Meta Muse Gadget SDK (Linux) with Bluetooth LE pairing support.
- Added native Home Assistant tool bridge for `homeassistant.call_service`, `homeassistant.get_state`, `homeassistant.list_states`, and `homeassistant.render_template`.
- Added automatic Supervisor token authentication.

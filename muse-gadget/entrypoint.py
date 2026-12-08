#!/usr/bin/env python3
# Modified in the DeemoTong v1.3.2 fork of Josh Archer's Muse Gadget add-on.
"""Entrypoint for the Home Assistant Muse Gadget Add-on.

Manages token loading from add-on options, persistent state in /data,
Bluetooth LE pairing, and launches the musegadget daemon with Home Assistant tools.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import sys
import time
from pathlib import Path

# Configure root logger
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("musegadget.entrypoint")

OPTIONS_FILE = Path("/data/options.json")
STATE_DIR = Path("/data")
PAIRING_FILE = STATE_DIR / "pairing.json"
IDENTITY_FILE = STATE_DIR / "identity.json"
NOTIFY_TOKEN_FILE = STATE_DIR / "notify_token"

# Add-on list options forwarded to ha_bridge as comma-separated environment variables.
SCOPING_OPTIONS = {
    "allowed_domains": "MUSE_ALLOWED_DOMAINS",
    "blocked_domains": "MUSE_BLOCKED_DOMAINS",
    "blocked_services": "MUSE_BLOCKED_SERVICES",
}


def load_options() -> dict:
    if OPTIONS_FILE.exists():
        try:
            with open(OPTIONS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as exc:
            log.warning("Could not read /data/options.json: %s", exc)
    return {}


def resolve_notify_token(options: dict) -> str:
    """Return the webhook token: the configured one, else a persisted generated one."""
    configured = str(options.get("notify_token") or "").strip()
    if configured:
        return configured
    try:
        if NOTIFY_TOKEN_FILE.exists():
            saved = NOTIFY_TOKEN_FILE.read_text(encoding="utf-8").strip()
            if saved:
                return saved
        token = secrets.token_urlsafe(24)
        NOTIFY_TOKEN_FILE.touch(mode=0o600)
        NOTIFY_TOKEN_FILE.write_text(token, encoding="utf-8")
        return token
    except OSError as exc:
        log.warning("Could not persist notify token (%s); using a temporary one.", exc)
        return secrets.token_urlsafe(24)


def export_scoping_options(options: dict) -> None:
    """Forward allowed/blocked domain lists to the bridge; unset keeps its defaults."""
    for option, env_name in SCOPING_OPTIONS.items():
        value = options.get(option)
        if isinstance(value, list):
            os.environ[env_name] = ",".join(str(v).strip() for v in value if str(v).strip())


def import_json_option(
    options: dict,
    option_name: str,
    dest: Path,
    required_keys: tuple[str, ...] = (),
) -> bool:
    """Import a JSON state file from an add-on option, once. Returns True if imported.

    Never overwrites an existing state file: pairing/identity on disk always
    wins over the option, so a stale paste cannot clobber a live pairing.
    """
    raw = str(options.get(option_name) or "").strip()
    if not raw or dest.exists():
        return False
    try:
        parsed = json.loads(raw)
    except Exception as exc:
        log.warning("Could not parse '%s' option: %s", option_name, exc)
        return False
    if not isinstance(parsed, dict) or not parsed:
        log.warning("'%s' option is not a JSON object; not importing %s.", option_name, dest.name)
        return False
    missing = [k for k in required_keys if k not in parsed]
    if missing:
        log.warning("'%s' option is missing %s; not importing %s.", option_name, missing, dest.name)
        return False
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(parsed, f, indent=2)
    return True


def main() -> int:
    log.info("Starting Home Assistant Muse Gadget Add-on...")

    options = load_options()
    sdk_token = options.get("sdk_token", "").strip() or os.environ.get("MUSEGADGET_SDK_TOKEN", "").strip()
    ha_url = options.get("ha_url", "").strip() or os.environ.get("HA_URL", "http://supervisor/core/api")
    ha_token = options.get("ha_token", "").strip() or os.environ.get("HA_TOKEN", "")

    # Validate SDK Token
    while not sdk_token:
        log.error("==================================================================")
        log.error(" [CONFIGURATION REQUIRED] No 'sdk_token' specified in Add-on config!")
        log.error(" 1. Visit: https://gadgets.muse.ai/settings/sdk-tokens")
        log.error(" 2. Generate or copy your SDK Token (starts with 'mgst_')")
        log.error(" 3. Paste it into Home Assistant -> Settings -> Add-ons -> Muse Gadget -> Configuration")
        log.error(" 4. Click 'Save' and restart this add-on.")
        log.error("==================================================================")
        time.sleep(30)
        options = load_options()
        sdk_token = options.get("sdk_token", "").strip()

    os.environ["MUSEGADGET_STATE_DIR"] = str(STATE_DIR)
    os.environ["MUSEGADGET_SDK_TOKEN"] = sdk_token
    os.environ["MUSEGADGET_RUN_AS"] = "muse"
    os.environ["HA_URL"] = ha_url
    if ha_token:
        os.environ["HA_TOKEN"] = ha_token

    export_scoping_options(options)

    notify_token = resolve_notify_token(options)
    os.environ["MUSE_NOTIFY_TOKEN"] = notify_token
    if not str(options.get("notify_token") or "").strip():
        # Never log the token itself: add-on logs are widely visible, and the
        # token grants the ability to inject messages into the Muse chat.
        log.info("------------------------------------------------------------------")
        log.info(" POST /notify on port 8099 requires an Authorization: Bearer header.")
        log.info(" A token was generated and stored at %s (mode 0600).", NOTIFY_TOKEN_FILE)
        log.info(" Set the 'notify_token' option to choose your own token instead.")
        log.info("------------------------------------------------------------------")

    # Install custom Home Assistant tools into COMMAND_SPECS & Executor
    try:
        from ha_bridge import install_ha_tools
        install_ha_tools()
    except Exception as exc:
        log.exception("Failed to install Home Assistant tools: %s", exc)

    # Check for direct pairing credentials injection from add-on options.
    # Device tokens in pairing.json are minted for a specific node identity,
    # so a pairing produced on another machine must travel with its
    # identity.json; importing one without the other can fail registration.
    pairing_opt = str(options.get("pairing_json") or "").strip()
    identity_opt = str(options.get("identity_json") or "").strip()
    if bool(pairing_opt) != bool(identity_opt):
        log.warning(
            "Only one of pairing_json/identity_json is set. If this pairing was "
            "produced on another machine, paste BOTH identity.json and "
            "pairing.json from that machine; tokens are bound to the identity."
        )
    if import_json_option(options, "identity_json", IDENTITY_FILE):
        log.info("==================================================================")
        log.info(" [IDENTITY IMPORTED] Successfully loaded identity.json from Add-on Config!")
        log.info("==================================================================")
    if import_json_option(options, "pairing_json", PAIRING_FILE, ("access_token", "refresh_token")):
        log.info("==================================================================")
        log.info(" [CREDENTIALS IMPORTED] Successfully loaded pairing.json from Add-on Config!")
        log.info(" Skipping Bluetooth LE setup.")
        log.info("==================================================================")

    # Check pairing state
    if not PAIRING_FILE.exists():
        log.info("------------------------------------------------------------------")
        log.info(" [PAIRING MODE ACTIVATED]")
        log.info(" Device is not paired with your Meta Muse account.")
        log.info(" Keeping Bluetooth LE pairing open for 10 minutes...")
        log.info("")
        log.info(" Action required:")
        log.info("   1. Open the Meta Muse mobile app on your smartphone.")
        log.info("   2. Go to Settings > Devices and turn on Developer mode.")
        log.info("   3. Tap '+' (Add Device) in the top-right corner.")
        log.info("   4. Select your device (it will appear as 'MuseGadgetXXXXXX').")
        log.info("   5. Choose your local Wi-Fi when prompted to finalize pairing.")
        log.info("------------------------------------------------------------------")

        # Apply BLE stability patches for BlueZ adapter & connection handling
        try:
            from ble_patch import apply_ble_patches
            apply_ble_patches()
        except RuntimeError as exc:
            if "no Bluetooth adapter found" in str(exc):
                log.error("==================================================================")
                log.error(" [BLUETOOTH ADAPTER NOT FOUND] Initial BLE pairing failed.")
                log.error(" Bluetooth LE is required for the 1-minute initial pairing.")
                log.error(" For VM/Proxmox/container: pass through USB Bluetooth device/dongle.")
                log.error(" (Combo Wi-Fi/BT cards expose Bluetooth on USB, not PCIe.)")
                log.error(" Check: lsusb | grep -i bluetooth && bluetoothctl list")
                log.error("==================================================================")
                log.error(" Sleeping 15s before exit so supervisor doesn't tight-loop...")
                time.sleep(15)
            raise
        except Exception as exc:
            log.exception("Failed to apply BLE stability patches: %s", exc)

        import argparse
        from musegadget.cli import cmd_pair

        pair_args = argparse.Namespace(
            command="pair",
            timeout=600,
            force=False,
            verbose=True,
        )
        rc = cmd_pair(pair_args)
        if rc != 0:
            log.warning("Pairing process returned code %d", rc)
    else:
        log.info("Pairing credentials found at %s. Skipping Bluetooth LE setup.", PAIRING_FILE)

    if not PAIRING_FILE.exists():
        log.warning("Pairing was not completed within the timeout window.")
        log.warning("Restarting pairing window...")
        # Re-exec for a clean process: exiting would leave the add-on stopped
        # unless the user has enabled the Supervisor watchdog.
        time.sleep(5)
        sys.stdout.flush()
        sys.stderr.flush()
        os.execv(sys.executable, [sys.executable, "-u", os.path.abspath(__file__)])

    log.info("Pairing credentials verified. Connecting to Muse cloud VM...")

    # Run service daemon
    from musegadget.cli import cmd_run
    import argparse
    run_args = argparse.Namespace(
        run_as="muse",
        command="run",
    )
    return cmd_run(run_args)


if __name__ == "__main__":
    sys.exit(main())

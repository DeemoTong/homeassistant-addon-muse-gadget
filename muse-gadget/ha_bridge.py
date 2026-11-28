"""Home Assistant Tool Bridge for Meta Muse Gadget SDK (Phase 2).

Provides deep integration between Meta Muse and Home Assistant:
- Area & Room Intelligence: homeassistant.list_areas, homeassistant.get_area_devices
- Room-level service targeting: area_id & target support in homeassistant.call_service
- Smart pagination & area filtering in homeassistant.list_states
- Energy & Power Telemetry: homeassistant.get_energy
- Proactive notifications: homeassistant.notify_muse and built-in HTTP webhook on port 8099
- History: homeassistant.get_history
- Fuzzy entity lookup: homeassistant.search_entities
- Domain/service scoping via the allowed_domains / blocked_domains / blocked_services options
- Automatic chat introduction upon connection
"""

from __future__ import annotations

import asyncio
import difflib
import hmac
import json
import logging
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any

from musegadget.executor import COMMAND_SPECS, Executor, error, ok

log = logging.getLogger("musegadget.ha_bridge")

# Global reference to running event loop and active Service / LinkSession
_main_loop: asyncio.AbstractEventLoop | None = None
_current_service: Any = None
_active_session: Any = None

# In-memory area registry cache
_area_cache: list[dict] | None = None
_area_cache_time: float = 0.0
AREA_CACHE_TTL_S = 120.0

# Add-on version, injected by the Supervisor at image build time (BUILD_VERSION).
ADDON_VERSION = os.environ.get("MUSE_ADDON_VERSION", "dev")

# Service-call keys that select what a service acts on. Home Assistant's REST
# API takes these at the top level of the service data; it has no "target" key.
TARGET_KEYS = ("entity_id", "area_id", "device_id", "floor_id", "label_id")

ENTITY_ID_RE = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")

# Scoping defaults, used when the add-on options do not override them.
DEFAULT_BLOCKED_DOMAINS = ("lock", "alarm_control_panel", "hassio")
DEFAULT_BLOCKED_SERVICES = ("homeassistant.stop", "homeassistant.restart")

MAX_NOTIFY_BODY_BYTES = 65536


def _csv_env(name: str, default: tuple[str, ...] = ()) -> set[str]:
    """Read a comma-separated option from the environment (unset -> default)."""
    raw = os.environ.get(name)
    if raw is None:
        return set(default)
    return {part.strip().lower() for part in raw.split(",") if part.strip()}


def _domain_of(entity_id: Any) -> str:
    return str(entity_id).split(".", 1)[0].strip().lower()


def domain_visible(domain: str) -> bool:
    """Whether Muse may see entities of this domain (allowed_domains option)."""
    allowed = _csv_env("MUSE_ALLOWED_DOMAINS")
    return not allowed or domain.lower() in allowed


def _visible_states(states: list) -> list:
    if not _csv_env("MUSE_ALLOWED_DOMAINS"):
        return states
    return [s for s in states if domain_visible(_domain_of(s.get("entity_id", "")))]


def _as_list(value: Any) -> list[str]:
    """Normalize an entity_id/area_id value (string, CSV string or list) to a list."""
    if value is None:
        return []
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    if isinstance(value, (list, tuple, set)):
        return [str(part).strip() for part in value if str(part).strip()]
    return [str(value)]


def service_call_denied(domain: str, service: str, service_data: dict) -> str | None:
    """Return a refusal message if scoping options forbid this service call."""
    domain = domain.lower()
    service = service.lower()
    allowed = _csv_env("MUSE_ALLOWED_DOMAINS")
    blocked = _csv_env("MUSE_BLOCKED_DOMAINS", DEFAULT_BLOCKED_DOMAINS)
    blocked_services = _csv_env("MUSE_BLOCKED_SERVICES", DEFAULT_BLOCKED_SERVICES)
    hint = " Change the Muse Gadget add-on configuration to permit it."

    if f"{domain}.{service}" in blocked_services:
        return f"Service '{domain}.{service}' is blocked by the add-on configuration.{hint}"

    # 'homeassistant' holds the generic turn_on/turn_off/toggle services; the
    # entities they act on are checked below.
    domains = [domain] if domain != "homeassistant" else []
    domains += [_domain_of(e) for e in _as_list(service_data.get("entity_id")) if "." in e]
    for d in domains:
        if d in blocked:
            return f"Domain '{d}' is blocked by the add-on configuration.{hint}"
        if allowed and d not in allowed:
            return f"Domain '{d}' is not in the add-on's allowed_domains list.{hint}"
    return None


def ha_api_call(endpoint: str, method: str = "GET", data: dict | None = None) -> Any:
    """Execute an HTTP request against Home Assistant API.

    Decoding follows the response's Content-Type contract: JSON bodies are
    parsed, anything else is returned as raw text. In particular the
    ``template`` endpoint is served by Home Assistant as plain text, so
    ordinary renderings such as ``on`` or ``23.5`` come back unchanged.
    Callers that intentionally render JSON templates (area discovery) decode
    the returned text explicitly with ``json.loads``.
    """
    ha_url = os.environ.get("HA_URL", "http://supervisor/core/api").rstrip("/")
    ha_token = os.environ.get("HA_TOKEN") or os.environ.get("SUPERVISOR_TOKEN", "")

    url = f"{ha_url}/{endpoint.lstrip('/')}"
    headers = {
        "Authorization": f"Bearer {ha_token}",
        "Content-Type": "application/json",
    }
    body = json.dumps(data).encode("utf-8") if data is not None else None
    req = urllib.request.Request(url, data=body, headers=headers, method=method)

    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8")
            if not raw:
                return {}
            content_type = resp.headers.get("Content-Type", "") or ""
            if "json" in content_type.lower():
                try:
                    return json.loads(raw)
                except json.JSONDecodeError:
                    log.warning(
                        "HA API returned Content-Type %r but the body is not valid JSON; returning raw text",
                        content_type,
                    )
                    return raw
            # Non-JSON contract (e.g. the plain-text template endpoint)
            return raw
    except urllib.error.HTTPError as exc:
        err_msg = exc.read().decode("utf-8", errors="replace")
        log.error("HA API HTTPError %d: %s", exc.code, err_msg)
        return {"error": f"Home Assistant HTTP {exc.code}: {err_msg}"}
    except Exception as exc:
        log.error("HA API request failed: %s", exc)
        return {"error": f"Failed to connect to Home Assistant: {exc}"}


def get_areas_registry(force_refresh: bool = False) -> list[dict]:
    """Retrieve all areas from Home Assistant with automatic caching.

    Uses Home Assistant's template rendering engine to query areas(), area_name(),
    and area_entities() safely without requiring WebSocket credentials.
    """
    global _area_cache, _area_cache_time
    now = time.monotonic()
    if not force_refresh and _area_cache is not None and (now - _area_cache_time) < AREA_CACHE_TTL_S:
        return _area_cache

    template = (
        '[{% for a in areas() %}'
        '{"area_id": {{ a | tojson }}, "name": {{ area_name(a) | tojson }}, '
        '"entities": {{ area_entities(a) | tojson }}}'
        '{% if not loop.last %},{% endif %}'
        '{% endfor %}]'
    )
    res = ha_api_call("template", method="POST", data={"template": template})
    # The template endpoint returns plain text (see ha_api_call); this caller
    # intentionally renders JSON, so it decodes the text explicitly.
    if isinstance(res, str):
        try:
            parsed = json.loads(res)
            if isinstance(parsed, list):
                _area_cache = parsed
                _area_cache_time = now
                return parsed
        except Exception as exc:
            log.warning("Could not parse area template response: %s", exc)
    elif isinstance(res, list):
        _area_cache = res
        _area_cache_time = now
        return res

    return _area_cache or []


def _norm(text: Any) -> str:
    return re.sub(r"[\s_.\-]+", " ", str(text).lower()).strip()


def match_areas(area_query: str) -> list[dict]:
    """Return candidate areas for a query: one exact match, or every partial match."""
    if not area_query or not str(area_query).strip():
        return []
    q = _norm(area_query)

    def _search(areas: list[dict]) -> list[dict]:
        exact = [a for a in areas if q in (_norm(a.get("area_id", "")), _norm(a.get("name", "")))]
        if exact:
            return exact[:1]
        return [a for a in areas if q in _norm(a.get("name", "")) or q in _norm(a.get("area_id", ""))]

    found = _search(get_areas_registry())
    if not found:
        # The area may have been created since the cache was filled.
        found = _search(get_areas_registry(force_refresh=True))
    return found


def resolve_area(area_query: str) -> dict | None:
    """Find an area by area_id or friendly name (case-insensitive).

    A partial name is accepted only when it identifies exactly one area, so a
    vague query such as "bed" never silently picks the first bedroom.
    """
    found = match_areas(area_query)
    return found[0] if len(found) == 1 else None


def area_lookup_error(area_query: str) -> str:
    """Explain why resolve_area() returned nothing for this query."""
    found = match_areas(area_query)
    if len(found) > 1:
        names = ", ".join(sorted(str(a.get("name") or a.get("area_id")) for a in found))
        return f"Area '{area_query}' is ambiguous; it matches: {names}. Ask which one is meant."
    known = ", ".join(sorted(str(a.get("name") or a.get("area_id")) for a in get_areas_registry()))
    suffix = f" Known areas: {known}." if known else ""
    return f"Area '{area_query}' was not found in Home Assistant.{suffix}"


def query_energy_telemetry() -> dict:
    """Query energy, power, solar, and battery telemetry from Home Assistant."""
    states = ha_api_call("states", method="GET")
    if isinstance(states, dict) and "error" in states:
        return states
    if not isinstance(states, list):
        return {"error": f"Unexpected states response: {states}"}

    metrics = []
    energy_classes = {"power", "energy", "battery", "voltage", "current", "apparent_power", "energy_storage"}
    energy_units = {"W", "kW", "MW", "Wh", "kWh", "MWh", "VA", "kVA"}

    for s in _visible_states(states):
        eid = str(s.get("entity_id", ""))
        if not eid.startswith("sensor."):
            continue
        attrs = s.get("attributes", {})
        dclass = str(attrs.get("device_class", "")).lower()
        unit = str(attrs.get("unit_of_measurement", ""))

        # Classify on what the sensor measures, not on its name: matching "%"
        # or words like "current" pulled in humidity and unrelated sensors.
        if dclass in energy_classes or unit in energy_units:
            metrics.append({
                "entity_id": eid,
                "friendly_name": attrs.get("friendly_name", eid),
                "state": s.get("state"),
                "unit": attrs.get("unit_of_measurement"),
                "device_class": attrs.get("device_class"),
            })

    # Sort prioritizing power/energy/battery classes
    def _sort_key(item: dict) -> int:
        dc = str(item.get("device_class", "")).lower()
        if dc == "power":
            return 0
        if dc == "energy":
            return 1
        if dc == "battery":
            return 2
        return 3

    metrics.sort(key=_sort_key)

    return {
        "count": len(metrics),
        "metrics": metrics[:60],  # Keep compact to fit well under 96 KiB
    }


def query_history(entity_id: str, hours: float, limit: int) -> dict:
    """Fetch recent state changes for one entity from the recorder."""
    now = datetime.now(timezone.utc)
    start = now - timedelta(hours=hours)
    query = urllib.parse.urlencode({"filter_entity_id": entity_id, "end_time": now.isoformat()})
    endpoint = (
        f"history/period/{urllib.parse.quote(start.isoformat())}"
        f"?{query}&minimal_response&no_attributes"
    )
    res = ha_api_call(endpoint, method="GET")
    if isinstance(res, dict) and "error" in res:
        return res
    if not isinstance(res, list):
        return {"error": f"Unexpected history response: {res}"}

    rows = res[0] if res and isinstance(res[0], list) else []
    changes = [
        {"state": r.get("state"), "at": r.get("last_changed") or r.get("last_updated")}
        for r in rows
        if isinstance(r, dict)
    ]
    total = len(changes)
    # The first row is the state at the start of the window, not a change.
    return {
        "entity_id": entity_id,
        "hours": hours,
        "total_changes": max(total - 1, 0),
        "truncated": total > limit,
        "changes": changes[-limit:],  # most recent last
    }


def search_entities(states: list, query: str, limit: int = 10) -> list[dict]:
    """Rank entities by how well their name, ID or area matches a free-text query."""
    q = _norm(query)
    tokens = q.split()
    if not tokens:
        return []

    area_of: dict[str, str] = {}
    for a in get_areas_registry():
        for eid in a.get("entities", []):
            area_of[eid] = str(a.get("name") or a.get("area_id") or "")

    ranked = []
    for s in states:
        eid = str(s.get("entity_id", ""))
        if "." not in eid:
            continue
        domain, object_id = eid.split(".", 1)
        attrs = s.get("attributes", {})
        name = _norm(attrs.get("friendly_name", ""))
        oid = _norm(object_id)
        area = area_of.get(eid, "")
        haystack = f"{name} {oid} {_norm(area)} {domain}"

        if q in (name, oid):
            score = 1.0
        else:
            token_hits = sum(1 for t in tokens if t in haystack) / len(tokens)
            ratio = max(
                difflib.SequenceMatcher(None, q, name).ratio() if name else 0.0,
                difflib.SequenceMatcher(None, q, oid).ratio(),
            )
            score = 0.6 * token_hits + 0.4 * ratio
            if q in name or q in oid:
                score = max(score, 0.85)
        if score < 0.4:
            continue
        ranked.append((score, eid, {
            "entity_id": eid,
            "friendly_name": attrs.get("friendly_name", eid),
            "state": s.get("state"),
            "area": area or None,
            "score": round(score, 2),
        }))

    ranked.sort(key=lambda item: (-item[0], item[1]))
    return [item[2] for item in ranked[:limit]]


def _http_response(status: bytes, payload: dict) -> bytes:
    body = json.dumps(payload).encode("utf-8")
    return (
        b"HTTP/1.1 " + status
        + b"\r\nContent-Type: application/json\r\nContent-Length: "
        + str(len(body)).encode("ascii")
        + b"\r\nConnection: close\r\n\r\n"
        + body
    )


def _is_loopback(peer: Any) -> bool:
    host = peer[0] if isinstance(peer, (tuple, list)) and peer else ""
    return host in ("127.0.0.1", "::1", "::ffff:127.0.0.1")


async def notify_muse_chat(message: str) -> dict:
    """Send a proactive chat message to Meta Muse via the active session or local socket."""
    global _active_session, _current_service
    session = _active_session or (getattr(_current_service, "_current", None) if _current_service else None)

    if session is not None and getattr(session, "registered_at", None) is not None:
        try:
            res = await session.send_chat(message)
            return res if isinstance(res, dict) else {"ok": True, "result": res}
        except Exception as exc:
            log.warning("Direct session.send_chat failed: %s", exc)

    # Fallback: connect to local UNIX domain socket
    sock_path = os.environ.get("MUSE_SOCKET", "/run/musegadget/musegadget.sock")
    try:
        reader, writer = await asyncio.open_unix_connection(sock_path)
        writer.write(json.dumps({"message": message}).encode("utf-8") + b"\n")
        await writer.drain()
        line = await asyncio.wait_for(reader.readline(), timeout=5.0)
        writer.close()
        await writer.wait_closed()
        if line:
            return json.loads(line.decode("utf-8"))
    except Exception as exc:
        log.warning("UNIX socket send failed (%s): %s", sock_path, exc)

    return {"ok": False, "error": "Muse Gadget is not connected to Meta Muse cloud session"}


class NotifyHttpServer:
    """Lightweight async HTTP notification server for Home Assistant automations."""

    def __init__(self, port: int = 8099):
        self.port = port
        self.server: asyncio.AbstractServer | None = None

    async def start(self) -> None:
        try:
            self.server = await asyncio.start_server(self._handle_client, "0.0.0.0", self.port)
            log.info("Started Home Assistant Muse notification HTTP server on port %d", self.port)
        except Exception as exc:
            log.warning("Could not start notification HTTP server on port %d: %s", self.port, exc)

    async def stop(self) -> None:
        if self.server:
            self.server.close()
            await self.server.wait_closed()
            log.info("Stopped notification HTTP server.")

    async def _handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            req_line = await asyncio.wait_for(reader.readline(), timeout=5.0)
            if not req_line:
                writer.close()
                return

            parts = req_line.decode("utf-8", errors="replace").split()
            if len(parts) < 2:
                writer.close()
                return
            method, path = parts[0].upper(), parts[1]

            # Read headers
            content_length = 0
            presented_token = ""
            while True:
                line = await asyncio.wait_for(reader.readline(), timeout=5.0)
                if not line or line in (b"\r\n", b"\n"):
                    break
                header_str = line.decode("utf-8", errors="replace")
                if ":" in header_str:
                    k, v = header_str.split(":", 1)
                    key = k.strip().lower()
                    if key == "content-length":
                        try:
                            content_length = int(v.strip())
                        except ValueError:
                            content_length = 0
                    elif key == "x-muse-token":
                        presented_token = v.strip()
                    elif key == "authorization" and v.strip().lower().startswith("bearer "):
                        presented_token = v.strip()[7:].strip()

            # GET /health or /status
            if method == "GET" and path in ("/health", "/status"):
                session = _active_session or (getattr(_current_service, "_current", None) if _current_service else None)
                connected = session is not None and getattr(session, "registered_at", None) is not None
                body = json.dumps({"status": "ok", "connected": connected, "version": ADDON_VERSION}).encode("utf-8")
                resp = (
                    b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: "
                    + str(len(body)).encode("ascii")
                    + b"\r\nConnection: close\r\n\r\n"
                    + body
                )
                writer.write(resp)
                await writer.drain()
                return

            # POST /notify
            if method == "POST" and path == "/notify":
                # Requests from outside the container must present the shared
                # token: a notification is text injected into the Muse agent's
                # chat, and the agent can control the home.
                if not _is_loopback(writer.get_extra_info("peername")):
                    expected = os.environ.get("MUSE_NOTIFY_TOKEN", "")
                    if not expected or not hmac.compare_digest(
                        presented_token.encode("utf-8"), expected.encode("utf-8")
                    ):
                        writer.write(_http_response(b"401 Unauthorized", {
                            "ok": False,
                            "error": "Missing or invalid token. Send 'Authorization: Bearer <notify_token>'.",
                        }))
                        await writer.drain()
                        return

                if content_length > MAX_NOTIFY_BODY_BYTES:
                    writer.write(_http_response(b"413 Payload Too Large", {
                        "ok": False,
                        "error": f"Body exceeds {MAX_NOTIFY_BODY_BYTES} bytes",
                    }))
                    await writer.drain()
                    return

                body_bytes = b""
                if content_length > 0:
                    body_bytes = await asyncio.wait_for(reader.readexactly(content_length), timeout=5.0)
                try:
                    payload = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
                except Exception:
                    payload = {}
                if not isinstance(payload, dict):
                    payload = {}

                message = payload.get("message")
                if not message or not isinstance(message, str) or not message.strip():
                    writer.write(_http_response(
                        b"400 Bad Request", {"ok": False, "error": "Missing or empty 'message' in JSON body"}
                    ))
                    await writer.drain()
                    return

                res = await notify_muse_chat(message.strip())
                status_code = b"200 OK" if res.get("ok") else b"503 Service Unavailable"
                writer.write(_http_response(status_code, res))
                await writer.drain()
                return

            # 404 for unknown endpoints
            not_found = b'{"error": "Not Found"}'
            resp = (
                b"HTTP/1.1 404 Not Found\r\nContent-Type: application/json\r\nContent-Length: "
                + str(len(not_found)).encode("ascii")
                + b"\r\nConnection: close\r\n\r\n"
                + not_found
            )
            writer.write(resp)
            await writer.drain()
        except Exception as exc:
            log.warning("HTTP handler error: %s", exc)
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass


async def _send_welcome_announcement(session) -> None:
    """Send an introductory welcome message into the user's Meta Muse chat."""
    await asyncio.sleep(2.0)
    try:
        # ha_api_call blocks (urllib); run it off the event loop so the link
        # session keeps servicing its socket while Home Assistant answers.
        states = await asyncio.to_thread(ha_api_call, "states", "GET")
        domains = set()
        count = 0
        if isinstance(states, list):
            states = _visible_states(states)
            count = len(states)
            for s in states:
                eid = s.get("entity_id", "")
                if "." in eid:
                    domains.add(eid.split(".", 1)[0])

        known = sorted(list(domains & {"light", "switch", "climate", "cover", "scene", "lock", "sensor", "media_player"}))
        domain_str = f" ({', '.join(known)})" if known else ""

        areas = await asyncio.to_thread(get_areas_registry)
        area_count = len(areas)
        area_str = f" across {area_count} rooms" if area_count > 0 else ""

        node_id = getattr(session._device, "node_id", "homelink")
        announcement = (
            f"Home Assistant is online and connected via your Muse Gadget ({node_id})! "
            f"Found {count} smart entities{area_str}{domain_str}. "
            "You can ask me to check device states, control lights by room, adjust thermostats, or query home energy."
        )
        log.info("Sending Home Assistant welcome announcement to Meta Muse chat...")
        res = await session.send_chat(announcement)
        if res and res.get("ok"):
            log.info("Welcome announcement successfully delivered to Meta Muse chat!")
        else:
            log.info("Chat announcement response: %s", res)
    except Exception as exc:
        log.warning("Failed to deliver welcome announcement to Muse: %s", exc)


def install_ha_tools() -> None:
    """Register Home Assistant tools in COMMAND_SPECS, hook Executor.run, Service.run, and LinkSession."""

    # 1. homeassistant.call_service
    COMMAND_SPECS["homeassistant.call_service"] = {
        "description": (
            "Call a service in Home Assistant to control smart devices (e.g. lights, "
            "switches, thermostats, media players, covers, locks, scenes, automations). "
            "Supports targeting individual entities or entire rooms/areas."
        ),
        "required": {
            "domain": {
                "type": "string",
                "description": "Integration domain, e.g. 'light', 'switch', 'climate', 'cover', 'media_player', 'scene', 'automation'.",
            },
            "service": {
                "type": "string",
                "description": "Action name, e.g. 'turn_on', 'turn_off', 'toggle', 'set_temperature', 'open_cover', 'trigger'.",
            },
        },
        "optional": {
            "service_data": {
                "type": "object",
                "description": "Parameters for the action, e.g. {'brightness_pct': 80} or {'temperature': 72}.",
            },
            "area_id": {
                "type": "string",
                "description": (
                    "Target an entire room by area name or ID (e.g. 'living_room' or 'Living Room'). "
                    "Must identify exactly one area."
                ),
            },
            "entity_id": {
                "type": "string",
                "description": "Target a specific device by entity ID (e.g. 'light.kitchen').",
            },
            "target": {
                "type": "object",
                "description": "Target object, e.g. {'area_id': 'living_room'} or {'entity_id': 'light.kitchen'}.",
            },
        },
        "timeout_ms": 15000,
    }

    # 2. homeassistant.get_state
    COMMAND_SPECS["homeassistant.get_state"] = {
        "description": "Fetch the current state and attributes of a specific Home Assistant entity.",
        "required": {
            "entity_id": {
                "type": "string",
                "description": "Entity ID, e.g. 'light.living_room', 'climate.thermostat', 'sensor.indoor_temperature'.",
            },
        },
        "timeout_ms": 10000,
    }

    # 3. homeassistant.list_states
    COMMAND_SPECS["homeassistant.list_states"] = {
        "description": (
            "List entities and their current state in Home Assistant. "
            "Supports filtering by domain or area/room, and includes pagination to support large homes."
        ),
        "optional": {
            "domain": {
                "type": "string",
                "description": "Filter domain, e.g. 'light', 'switch', 'climate', 'sensor', 'scene'.",
            },
            "area": {
                "type": "string",
                "description": "Filter by room or area name or ID (e.g. 'living_room', 'Kitchen').",
            },
            "limit": {
                "type": "integer",
                "description": "Maximum number of entities to return per page (1-100, default 50).",
            },
            "offset": {
                "type": "integer",
                "description": "Zero-based pagination offset (default 0).",
            },
        },
        "timeout_ms": 15000,
    }

    # 4. homeassistant.list_areas
    COMMAND_SPECS["homeassistant.list_areas"] = {
        "description": (
            "List all configured rooms and areas in Home Assistant, including their area ID, "
            "friendly name, and count of associated smart devices."
        ),
        "optional": {},
        "timeout_ms": 10000,
    }

    # 5. homeassistant.get_area_devices
    COMMAND_SPECS["homeassistant.get_area_devices"] = {
        "description": (
            "Get all smart devices and entities located in a specific room or area in Home Assistant. "
            "Allows inspecting everything in a room (lights, thermostats, sensors, etc.)."
        ),
        "required": {
            "area": {
                "type": "string",
                "description": "Area name or ID, e.g. 'Living Room', 'kitchen', 'master_bedroom'.",
            },
        },
        "optional": {
            "domain": {
                "type": "string",
                "description": "Optional domain filter, e.g. 'light', 'climate', 'switch', 'sensor'.",
            },
        },
        "timeout_ms": 15000,
    }

    # 6. homeassistant.get_energy
    COMMAND_SPECS["homeassistant.get_energy"] = {
        "description": (
            "Query Home Assistant Energy and Power telemetry (solar production, grid consumption, "
            "battery storage, and major power loads)."
        ),
        "optional": {},
        "timeout_ms": 15000,
    }

    # 7. homeassistant.notify_muse
    COMMAND_SPECS["homeassistant.notify_muse"] = {
        "description": "Send a chat notification or proactive alert directly to the user's Meta Muse chat.",
        "required": {
            "message": {
                "type": "string",
                "description": "The message text to send to Meta Muse.",
            },
        },
        "timeout_ms": 10000,
    }

    # 8. homeassistant.render_template
    COMMAND_SPECS["homeassistant.render_template"] = {
        "description": "Evaluate a Jinja2 template in Home Assistant to query complex states or calculations.",
        "required": {
            "template": {
                "type": "string",
                "description": "Jinja2 template string, e.g. \"{{ states('sensor.outside_temperature') }}\".",
            },
        },
        "timeout_ms": 10000,
    }

    # 9. homeassistant.get_history
    COMMAND_SPECS["homeassistant.get_history"] = {
        "description": (
            "Get the recent state history of one Home Assistant entity, e.g. to answer "
            "'when was the garage door last opened?' or 'how warm did the nursery get overnight?'. "
            "Returns state changes oldest to newest."
        ),
        "required": {
            "entity_id": {
                "type": "string",
                "description": "Entity ID, e.g. 'cover.garage_door' or 'sensor.nursery_temperature'.",
            },
        },
        "optional": {
            "hours": {
                "type": "number",
                "description": "How far back to look, in hours (default 24, max 168).",
            },
            "limit": {
                "type": "integer",
                "description": "Maximum number of most-recent state changes to return (1-200, default 50).",
            },
        },
        "timeout_ms": 20000,
    }

    # 10. homeassistant.search_entities
    COMMAND_SPECS["homeassistant.search_entities"] = {
        "description": (
            "Find entities by a free-text description such as 'desk lamp' or 'garage door'. "
            "Returns ranked candidates with their room. Use this to pick the right entity_id, "
            "and ask the user to choose when several candidates score similarly."
        ),
        "required": {
            "query": {
                "type": "string",
                "description": "Words describing the device, e.g. 'bedroom lamp' or 'front door sensor'.",
            },
        },
        "optional": {
            "domain": {
                "type": "string",
                "description": "Restrict to one domain, e.g. 'light', 'switch', 'cover'.",
            },
            "area": {
                "type": "string",
                "description": "Restrict to one room or area by name or ID.",
            },
            "limit": {
                "type": "integer",
                "description": "Maximum number of candidates to return (1-25, default 10).",
            },
        },
        "timeout_ms": 15000,
    }

    original_run = Executor.run

    def patched_run(self: Executor, command: str, params: dict, timeout_ms: int | None = None) -> dict:
        global _main_loop, _active_session, _current_service

        if command == "homeassistant.call_service":
            domain = str(params.get("domain", "")).strip()
            service = str(params.get("service", "")).strip()
            service_data = dict(params.get("service_data") or {})

            if not domain or not service:
                return error("Both 'domain' and 'service' are required.")

            # Home Assistant's REST API has no "target" key: the selectors go at
            # the top level of the service data. Flatten every way the caller
            # may have expressed a target (explicit params win).
            target: dict = {}
            for source in (service_data.pop("target", None), params.get("target")):
                if isinstance(source, dict):
                    target.update(source)
            for key in TARGET_KEYS:
                if params.get(key):
                    target[key] = params[key]
            for key in TARGET_KEYS:
                if target.get(key):
                    service_data[key] = target[key]

            # Resolve room names to area IDs; refuse vague or unknown rooms
            # rather than acting on the wrong one.
            if service_data.get("area_id"):
                area_ids = []
                for raw_area in _as_list(service_data["area_id"]):
                    resolved = resolve_area(raw_area)
                    if resolved:
                        area_ids.append(resolved["area_id"])
                    elif get_areas_registry():
                        return error(area_lookup_error(raw_area))
                    else:
                        # Area registry unavailable; let Home Assistant validate it.
                        area_ids.append(raw_area)
                service_data["area_id"] = area_ids[0] if len(area_ids) == 1 else area_ids

            denied = service_call_denied(domain, service, service_data)
            if denied:
                return error(denied)

            res = ha_api_call(f"services/{domain}/{service}", method="POST", data=service_data)
            if isinstance(res, dict) and "error" in res:
                return error(res["error"])
            return ok({"success": True, "result": res})

        if command == "homeassistant.get_state":
            entity_id = str(params.get("entity_id", "")).strip()
            if not entity_id:
                return error("'entity_id' is required.")
            if not ENTITY_ID_RE.match(entity_id):
                return error(f"'{entity_id}' is not a valid entity ID (expected e.g. 'light.kitchen').")
            if not domain_visible(_domain_of(entity_id)):
                return error(f"Domain '{_domain_of(entity_id)}' is not in the add-on's allowed_domains list.")

            res = ha_api_call(f"states/{entity_id}", method="GET")
            if isinstance(res, dict) and "error" in res:
                return error(res["error"])
            return ok({"entity": res})

        if command == "homeassistant.list_states":
            domain = params.get("domain")
            area = params.get("area")
            try:
                limit = min(max(int(params.get("limit", 50)), 1), 100)
            except (ValueError, TypeError):
                limit = 50
            try:
                offset = max(int(params.get("offset", 0)), 0)
            except (ValueError, TypeError):
                offset = 0

            states = ha_api_call("states", method="GET")
            if isinstance(states, dict) and "error" in states:
                return error(states["error"])
            if not isinstance(states, list):
                return error(f"Unexpected response from Home Assistant: {states}")
            states = _visible_states(states)

            # Filter by area if requested
            if area:
                resolved = resolve_area(str(area))
                if resolved:
                    allowed_entities = set(resolved.get("entities", []))
                    states = [s for s in states if s.get("entity_id") in allowed_entities]
                else:
                    return ok({
                        "count": 0,
                        "total": 0,
                        "offset": offset,
                        "limit": limit,
                        "has_more": False,
                        "entities": [],
                        "warning": area_lookup_error(str(area)),
                    })

            # Filter by domain if requested
            if domain:
                domain_prefix = f"{str(domain).strip().lower()}."
                states = [s for s in states if s.get("entity_id", "").startswith(domain_prefix)]

            total = len(states)
            paged_states = states[offset : offset + limit]

            # Compact representation to keep payload safely within Noise limits
            summary = []
            for s in paged_states:
                attrs = s.get("attributes", {})
                summary.append({
                    "entity_id": s.get("entity_id"),
                    "state": s.get("state"),
                    "friendly_name": attrs.get("friendly_name", s.get("entity_id")),
                    "unit": attrs.get("unit_of_measurement"),
                })

            return ok({
                "count": len(summary),
                "total": total,
                "offset": offset,
                "limit": limit,
                "has_more": (offset + len(summary)) < total,
                "entities": summary,
            })

        if command == "homeassistant.list_areas":
            areas = get_areas_registry()
            summary = [
                {
                    "area_id": a.get("area_id"),
                    "name": a.get("name"),
                    "entity_count": len(a.get("entities", [])),
                }
                for a in areas
            ]
            return ok({"count": len(summary), "areas": summary})

        if command == "homeassistant.get_area_devices":
            area_query = str(params.get("area", "")).strip()
            domain_filter = params.get("domain")
            if not area_query:
                return error("'area' is required.")

            resolved = resolve_area(area_query)
            if not resolved:
                return error(area_lookup_error(area_query))

            entity_ids = set(resolved.get("entities", []))
            if domain_filter:
                d_prefix = f"{str(domain_filter).strip().lower()}."
                entity_ids = {e for e in entity_ids if e.startswith(d_prefix)}

            states = ha_api_call("states", method="GET")
            if isinstance(states, dict) and "error" in states:
                return error(states["error"])
            if not isinstance(states, list):
                return error(f"Unexpected response from Home Assistant: {states}")

            items = []
            for s in _visible_states(states):
                eid = s.get("entity_id", "")
                if eid in entity_ids:
                    attrs = s.get("attributes", {})
                    items.append({
                        "entity_id": eid,
                        "friendly_name": attrs.get("friendly_name", eid),
                        "state": s.get("state"),
                        "domain": eid.split(".", 1)[0] if "." in eid else "",
                        "device_class": attrs.get("device_class"),
                        "unit": attrs.get("unit_of_measurement"),
                    })

            return ok({
                "area_id": resolved.get("area_id"),
                "area_name": resolved.get("name"),
                "count": len(items),
                "entities": items,
            })

        if command == "homeassistant.get_energy":
            telemetry = query_energy_telemetry()
            if isinstance(telemetry, dict) and "error" in telemetry:
                return error(telemetry["error"])
            return ok(telemetry)

        if command == "homeassistant.notify_muse":
            message = str(params.get("message", "")).strip()
            if not message:
                return error("'message' is required.")

            session = _active_session or (getattr(_current_service, "_current", None) if _current_service else None)
            if session is None or getattr(session, "registered_at", None) is None:
                return error("Muse Gadget is not currently connected to Meta Muse cloud session.")

            loop = _main_loop
            if loop and loop.is_running():
                try:
                    fut = asyncio.run_coroutine_threadsafe(session.send_chat(message), loop)
                    res = fut.result(timeout=10.0)
                    return ok({"delivered": True, "result": res})
                except Exception as exc:
                    return error(f"Failed to deliver notification to Meta Muse: {exc}")
            else:
                return error("Internal event loop is not active.")

        if command == "homeassistant.get_history":
            entity_id = str(params.get("entity_id", "")).strip().lower()
            if not ENTITY_ID_RE.match(entity_id):
                return error("'entity_id' is required and must look like 'cover.garage_door'.")
            if not domain_visible(_domain_of(entity_id)):
                return error(f"Domain '{_domain_of(entity_id)}' is not in the add-on's allowed_domains list.")
            try:
                hours = min(max(float(params.get("hours", 24)), 0.1), 168.0)
            except (ValueError, TypeError):
                hours = 24.0
            try:
                limit = min(max(int(params.get("limit", 50)), 1), 200)
            except (ValueError, TypeError):
                limit = 50

            history = query_history(entity_id, hours, limit)
            if "error" in history:
                return error(history["error"])
            return ok(history)

        if command == "homeassistant.search_entities":
            query = str(params.get("query", "")).strip()
            if not query:
                return error("'query' is required.")
            try:
                limit = min(max(int(params.get("limit", 10)), 1), 25)
            except (ValueError, TypeError):
                limit = 10

            states = ha_api_call("states", method="GET")
            if isinstance(states, dict) and "error" in states:
                return error(states["error"])
            if not isinstance(states, list):
                return error(f"Unexpected response from Home Assistant: {states}")
            states = _visible_states(states)

            domain = params.get("domain")
            if domain:
                prefix = f"{str(domain).strip().lower()}."
                states = [s for s in states if str(s.get("entity_id", "")).startswith(prefix)]
            area = params.get("area")
            if area:
                resolved = resolve_area(str(area))
                if not resolved:
                    return error(area_lookup_error(str(area)))
                in_area = set(resolved.get("entities", []))
                states = [s for s in states if s.get("entity_id") in in_area]

            matches = search_entities(states, query, limit)
            return ok({"query": query, "count": len(matches), "matches": matches})

        if command == "homeassistant.render_template":
            template_str = params.get("template", "")
            res = ha_api_call("template", method="POST", data={"template": template_str})
            if isinstance(res, dict) and "error" in res:
                return error(res["error"])
            return ok({"rendered": res})

        return original_run(self, command, params, timeout_ms)

    Executor.run = patched_run
    log.info("Installed Home Assistant Phase 2 tool handlers in Executor.")

    # Hook LinkSession to capture active session and deliver welcome announcement
    try:
        from musegadget.link_client import LinkSession

        orig_handle = LinkSession._handle
        announced = set()

        def patched_handle(self: LinkSession, message: dict):
            global _active_session
            _active_session = self
            outcome = orig_handle(self, message)
            if message.get("id") == self._register_id and message.get("method") is None and not message.get("error"):
                node_id = getattr(self._device, "node_id", "homelink")
                if node_id not in announced:
                    announced.add(node_id)
                    asyncio.create_task(_send_welcome_announcement(self))
            return outcome

        LinkSession._handle = patched_handle
        log.info("Installed Meta Muse session and chat announcement hook.")
    except Exception as exc:
        log.warning("Could not install LinkSession hook: %s", exc)

    # Hook Service.run to run the notification HTTP server alongside the daemon
    try:
        from musegadget.service import Service

        orig_service_run = Service.run

        async def patched_service_run(self: Service):
            global _current_service, _main_loop
            _current_service = self
            _main_loop = asyncio.get_running_loop()

            port = int(os.environ.get("MUSE_NOTIFY_PORT", "8099"))
            http_server = NotifyHttpServer(port=port)
            await http_server.start()
            try:
                return await orig_service_run(self)
            finally:
                await http_server.stop()

        Service.run = patched_service_run
        log.info("Installed Service notification HTTP server hook.")
    except Exception as exc:
        log.warning("Could not install Service hook: %s", exc)

"""Unit tests for Phase 2 Home Assistant Tool Bridge and Notification Server."""

from __future__ import annotations

import asyncio
import io
import json
import os
import sys
import time
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

# Ensure muse-gadget directory is on sys.path dynamically
app_dir = Path(__file__).resolve().parent.parent / "muse-gadget"
if app_dir.exists():
    sys.path.insert(0, str(app_dir))
if Path("/app").exists():
    sys.path.insert(0, "/app")
if Path("/tmp/muse-gadget-sdk/linux/src").exists():
    sys.path.insert(0, "/tmp/muse-gadget-sdk/linux/src")

import ha_bridge
from musegadget.executor import COMMAND_SPECS, Executor


class TestHaBridgePhase2(unittest.TestCase):
    def setUp(self):
        # Reset cache before each test
        ha_bridge._area_cache = None
        ha_bridge._area_cache_time = 0.0
        ha_bridge._active_session = None
        ha_bridge._current_service = None
        ha_bridge.install_ha_tools()
        self.executor = Executor(MagicMock(uid=1000, gid=1000, name="muse"))

    def test_command_specs_registered(self):
        """Verify all Phase 2 tools are registered with schemas in COMMAND_SPECS."""
        expected_tools = [
            "homeassistant.call_service",
            "homeassistant.get_state",
            "homeassistant.list_states",
            "homeassistant.list_areas",
            "homeassistant.get_area_devices",
            "homeassistant.get_energy",
            "homeassistant.notify_muse",
            "homeassistant.render_template",
            "homeassistant.get_history",
            "homeassistant.search_entities",
        ]
        for tool in expected_tools:
            self.assertIn(tool, COMMAND_SPECS, f"Tool {tool} must be in COMMAND_SPECS")

    @patch("ha_bridge.ha_api_call")
    def test_list_areas(self, mock_api):
        """Verify homeassistant.list_areas returns area metadata."""
        mock_api.return_value = [
            {"area_id": "living_room", "name": "Living Room", "entities": ["light.living_room_1", "switch.fan"]},
            {"area_id": "kitchen", "name": "Kitchen", "entities": ["light.kitchen"]},
        ]
        res = self.executor.run("homeassistant.list_areas", {})
        self.assertTrue(res.get("ok"))
        out = res.get("payload", {})
        self.assertEqual(out.get("count"), 2)
        self.assertEqual(out["areas"][0]["area_id"], "living_room")
        self.assertEqual(out["areas"][0]["name"], "Living Room")
        self.assertEqual(out["areas"][0]["entity_count"], 2)

    @patch("ha_bridge.ha_api_call")
    def test_get_area_devices(self, mock_api):
        """Verify homeassistant.get_area_devices resolves room and filters entities."""
        def side_effect(endpoint, method="GET", data=None):
            if endpoint == "template":
                return [
                    {"area_id": "living_room", "name": "Living Room", "entities": ["light.lr_main", "sensor.lr_temp"]},
                ]
            if endpoint == "states":
                return [
                    {"entity_id": "light.lr_main", "state": "on", "attributes": {"friendly_name": "Living Room Light"}},
                    {"entity_id": "sensor.lr_temp", "state": "72.4", "attributes": {"unit_of_measurement": "°F", "device_class": "temperature"}},
                    {"entity_id": "light.bedroom", "state": "off", "attributes": {}},
                ]
            return {}

        mock_api.side_effect = side_effect

        # Query by friendly name
        res = self.executor.run("homeassistant.get_area_devices", {"area": "living room"})
        self.assertTrue(res.get("ok"))
        out = res.get("payload", {})
        self.assertEqual(out.get("area_id"), "living_room")
        self.assertEqual(out.get("count"), 2)
        entity_ids = [e["entity_id"] for e in out.get("entities", [])]
        self.assertIn("light.lr_main", entity_ids)
        self.assertIn("sensor.lr_temp", entity_ids)
        self.assertNotIn("light.bedroom", entity_ids)

        # Query with domain filter
        res_filtered = self.executor.run("homeassistant.get_area_devices", {"area": "Living Room", "domain": "light"})
        out_filtered = res_filtered.get("payload", {})
        self.assertEqual(out_filtered.get("count"), 1)
        self.assertEqual(out_filtered["entities"][0]["entity_id"], "light.lr_main")

    @patch("ha_bridge.ha_api_call")
    def test_call_service_with_area_target(self, mock_api):
        """Verify homeassistant.call_service properly constructs area targets."""
        ha_bridge._area_cache = [{"area_id": "living_room", "name": "Living Room", "entities": []}]
        ha_bridge._area_cache_time = time.monotonic()
        mock_api.return_value = [{"entity_id": "light.living_room_1"}]

        res = self.executor.run("homeassistant.call_service", {
            "domain": "light",
            "service": "turn_off",
            "area_id": "Living Room",
        })
        self.assertTrue(res.get("ok"))
        mock_api.assert_called_with(
            "services/light/turn_off",
            method="POST",
            data={"area_id": "living_room"},
        )

    @patch("ha_bridge.ha_api_call")
    def test_call_service_flattens_target(self, mock_api):
        """The REST API has no 'target' key; selectors must be top-level service data."""
        ha_bridge._area_cache = [{"area_id": "kitchen", "name": "Kitchen", "entities": []}]
        ha_bridge._area_cache_time = time.monotonic()
        mock_api.return_value = []

        res = self.executor.run("homeassistant.call_service", {
            "domain": "light",
            "service": "turn_on",
            "service_data": {"brightness_pct": 80},
            "target": {"entity_id": "light.desk", "area_id": "Kitchen"},
        })
        self.assertTrue(res.get("ok"))
        mock_api.assert_called_with(
            "services/light/turn_on",
            method="POST",
            data={"brightness_pct": 80, "entity_id": "light.desk", "area_id": "kitchen"},
        )

    @patch("ha_bridge.ha_api_call")
    def test_call_service_rejects_ambiguous_area(self, mock_api):
        """A partial room name matching several areas must not pick one silently."""
        ha_bridge._area_cache = [
            {"area_id": "master_bedroom", "name": "Master Bedroom", "entities": []},
            {"area_id": "guest_bedroom", "name": "Guest Bedroom", "entities": []},
        ]
        ha_bridge._area_cache_time = time.monotonic()
        mock_api.return_value = json.dumps(ha_bridge._area_cache)

        res = self.executor.run("homeassistant.call_service", {
            "domain": "light", "service": "turn_off", "area_id": "bedroom",
        })
        self.assertFalse(res.get("ok"))
        self.assertIn("ambiguous", json.dumps(res))
        self.assertFalse(any(c.args and c.args[0].startswith("services/") for c in mock_api.call_args_list))

        # A unique partial name still resolves.
        res = self.executor.run("homeassistant.call_service", {
            "domain": "light", "service": "turn_off", "area_id": "guest",
        })
        self.assertTrue(res.get("ok"))
        mock_api.assert_called_with("services/light/turn_off", method="POST", data={"area_id": "guest_bedroom"})

    @patch("ha_bridge.ha_api_call")
    def test_call_service_scoping(self, mock_api):
        """Blocked domains/services are refused by default; options can change that."""
        mock_api.return_value = []
        run = self.executor.run
        with patch.dict(os.environ, {}, clear=False):
            for key in ("MUSE_ALLOWED_DOMAINS", "MUSE_BLOCKED_DOMAINS", "MUSE_BLOCKED_SERVICES"):
                os.environ.pop(key, None)

            self.assertFalse(run("homeassistant.call_service", {
                "domain": "lock", "service": "unlock", "entity_id": "lock.front_door"}).get("ok"))
            self.assertFalse(run("homeassistant.call_service", {
                "domain": "homeassistant", "service": "restart"}).get("ok"))
            # Generic service aimed at a blocked entity
            self.assertFalse(run("homeassistant.call_service", {
                "domain": "homeassistant", "service": "turn_on",
                "entity_id": "alarm_control_panel.home"}).get("ok"))
            mock_api.assert_not_called()

            self.assertTrue(run("homeassistant.call_service", {
                "domain": "light", "service": "turn_on", "entity_id": "light.desk"}).get("ok"))

            # User clears the block list
            os.environ["MUSE_BLOCKED_DOMAINS"] = ""
            self.assertTrue(run("homeassistant.call_service", {
                "domain": "lock", "service": "lock", "entity_id": "lock.front_door"}).get("ok"))

            # Allow-list restricts control and visibility
            os.environ["MUSE_ALLOWED_DOMAINS"] = "light, climate"
            self.assertFalse(run("homeassistant.call_service", {
                "domain": "switch", "service": "turn_on", "entity_id": "switch.fan"}).get("ok"))
            self.assertFalse(run("homeassistant.get_state", {"entity_id": "switch.fan"}).get("ok"))
            mock_api.return_value = [
                {"entity_id": "light.desk", "state": "on", "attributes": {}},
                {"entity_id": "switch.fan", "state": "on", "attributes": {}},
            ]
            out = run("homeassistant.list_states", {}).get("payload", {})
            self.assertEqual([e["entity_id"] for e in out["entities"]], ["light.desk"])

    @patch("ha_bridge.ha_api_call")
    def test_get_state_rejects_malformed_entity_id(self, mock_api):
        res = self.executor.run("homeassistant.get_state", {"entity_id": "../services"})
        self.assertFalse(res.get("ok"))
        mock_api.assert_not_called()

    @patch("ha_bridge.ha_api_call")
    def test_get_history(self, mock_api):
        """Verify homeassistant.get_history queries the recorder and trims to the newest changes."""
        mock_api.return_value = [[
            {"entity_id": "cover.garage", "state": "closed", "last_changed": "2026-01-01T00:00:00+00:00"},
            {"state": "open", "last_changed": "2026-01-01T07:30:00+00:00"},
            {"state": "closed", "last_changed": "2026-01-01T07:45:00+00:00"},
        ]]
        res = self.executor.run("homeassistant.get_history", {"entity_id": "cover.garage", "hours": 12, "limit": 2})
        self.assertTrue(res.get("ok"))
        out = res.get("payload", {})
        self.assertEqual(out["total_changes"], 2)
        self.assertTrue(out["truncated"])
        self.assertEqual([c["state"] for c in out["changes"]], ["open", "closed"])
        endpoint = mock_api.call_args.args[0]
        self.assertTrue(endpoint.startswith("history/period/"))
        self.assertIn("filter_entity_id=cover.garage", endpoint)
        self.assertIn("minimal_response", endpoint)
        self.assertNotIn("+", endpoint.split("?")[0])  # timestamp is URL-encoded

        # No recorder data
        mock_api.return_value = []
        out = self.executor.run("homeassistant.get_history", {"entity_id": "cover.garage"}).get("payload", {})
        self.assertEqual(out["changes"], [])

        self.assertFalse(self.executor.run("homeassistant.get_history", {"entity_id": "garage"}).get("ok"))

    @patch("ha_bridge.ha_api_call")
    def test_search_entities(self, mock_api):
        """Verify homeassistant.search_entities ranks fuzzy matches and reports rooms."""
        ha_bridge._area_cache = [
            {"area_id": "office", "name": "Office", "entities": ["light.desk_lamp"]},
            {"area_id": "bedroom", "name": "Bedroom", "entities": ["light.bedside_lamp"]},
        ]
        ha_bridge._area_cache_time = time.monotonic()
        mock_api.return_value = [
            {"entity_id": "light.desk_lamp", "state": "on", "attributes": {"friendly_name": "Desk Lamp"}},
            {"entity_id": "light.bedside_lamp", "state": "off", "attributes": {"friendly_name": "Bedside Lamp"}},
            {"entity_id": "sensor.outdoor_temperature", "state": "12", "attributes": {"friendly_name": "Outdoor Temperature"}},
            {"entity_id": "switch.lamp_timer", "state": "off", "attributes": {"friendly_name": "Lamp Timer"}},
        ]
        out = self.executor.run("homeassistant.search_entities", {"query": "desk lamp"}).get("payload", {})
        self.assertEqual(out["matches"][0]["entity_id"], "light.desk_lamp")
        self.assertEqual(out["matches"][0]["area"], "Office")
        self.assertNotIn("sensor.outdoor_temperature", [m["entity_id"] for m in out["matches"]])

        # Vague query returns every lamp so Muse can ask which one
        out = self.executor.run("homeassistant.search_entities", {"query": "lamp", "domain": "light"}).get("payload", {})
        self.assertEqual({m["entity_id"] for m in out["matches"]}, {"light.desk_lamp", "light.bedside_lamp"})

        # Room words in the query and the area filter both narrow results
        out = self.executor.run("homeassistant.search_entities", {"query": "bedroom lamp"}).get("payload", {})
        self.assertEqual(out["matches"][0]["entity_id"], "light.bedside_lamp")
        out = self.executor.run("homeassistant.search_entities", {"query": "lamp", "area": "office"}).get("payload", {})
        self.assertEqual([m["entity_id"] for m in out["matches"]], ["light.desk_lamp"])

    @patch("ha_bridge.ha_api_call")
    def test_list_states_pagination_and_area_filter(self, mock_api):
        """Verify pagination (limit/offset/has_more) and area filtering in list_states."""
        ha_bridge._area_cache = [
            {"area_id": "kitchen", "name": "Kitchen", "entities": ["light.k1", "light.k2", "switch.coffee"]},
        ]
        ha_bridge._area_cache_time = time.monotonic()
        all_states = [
            {"entity_id": f"light.item_{i}", "state": "off", "attributes": {"friendly_name": f"Item {i}"}}
            for i in range(120)
        ] + [
            {"entity_id": "light.k1", "state": "on", "attributes": {"friendly_name": "Kitchen 1"}},
            {"entity_id": "light.k2", "state": "off", "attributes": {"friendly_name": "Kitchen 2"}},
            {"entity_id": "switch.coffee", "state": "off", "attributes": {"friendly_name": "Coffee Maker"}},
        ]
        mock_api.return_value = all_states

        # 1. Test pagination on all states (limit 50, offset 0)
        res = self.executor.run("homeassistant.list_states", {"limit": 50, "offset": 0})
        self.assertTrue(res.get("ok"))
        out = res.get("payload", {})
        self.assertEqual(out.get("total"), 123)
        self.assertEqual(out.get("count"), 50)
        self.assertEqual(out.get("offset"), 0)
        self.assertTrue(out.get("has_more"))

        # 2. Test pagination offset (limit 50, offset 100)
        res2 = self.executor.run("homeassistant.list_states", {"limit": 50, "offset": 100})
        out2 = res2.get("payload", {})
        self.assertEqual(out2.get("count"), 23)
        self.assertFalse(out2.get("has_more"))

        # 3. Test area filter
        res_area = self.executor.run("homeassistant.list_states", {"area": "Kitchen"})
        out_area = res_area.get("payload", {})
        self.assertEqual(out_area.get("total"), 3)
        self.assertEqual(out_area.get("count"), 3)
        self.assertFalse(out_area.get("has_more"))

    @patch("ha_bridge.ha_api_call")
    def test_get_energy_telemetry(self, mock_api):
        """Verify homeassistant.get_energy extracts energy and power telemetry."""
        mock_api.return_value = [
            {"entity_id": "sensor.grid_power", "state": "1250", "attributes": {"unit_of_measurement": "W", "device_class": "power", "friendly_name": "Grid Power"}},
            {"entity_id": "sensor.solar_inverter", "state": "3400", "attributes": {"unit_of_measurement": "W", "device_class": "power", "friendly_name": "Solar"}},
            {"entity_id": "sensor.battery_soc", "state": "85", "attributes": {"unit_of_measurement": "%", "device_class": "battery", "friendly_name": "Battery Level"}},
            {"entity_id": "sensor.weather_temp", "state": "70", "attributes": {"unit_of_measurement": "°F", "device_class": "temperature"}},
            {"entity_id": "sensor.bathroom_humidity", "state": "55", "attributes": {"unit_of_measurement": "%", "device_class": "humidity"}},
            {"entity_id": "sensor.current_weather", "state": "sunny", "attributes": {}},
        ]
        res = self.executor.run("homeassistant.get_energy", {})
        self.assertTrue(res.get("ok"))
        out = res.get("payload", {})
        self.assertEqual(out.get("count"), 3)
        entity_ids = [m["entity_id"] for m in out.get("metrics", [])]
        self.assertIn("sensor.grid_power", entity_ids)
        self.assertIn("sensor.solar_inverter", entity_ids)
        self.assertIn("sensor.battery_soc", entity_ids)
        self.assertNotIn("sensor.weather_temp", entity_ids)
        self.assertNotIn("sensor.bathroom_humidity", entity_ids)
        self.assertNotIn("sensor.current_weather", entity_ids)


class TestHttpNotificationServer(unittest.IsolatedAsyncioTestCase):
    async def test_notify_http_server(self):
        """Verify the built-in HTTP server responds to /health and /notify."""
        server = ha_bridge.NotifyHttpServer(port=8199)
        await server.start()
        try:
            # Test /health
            reader, writer = await asyncio.open_connection("127.0.0.1", 8199)
            writer.write(b"GET /health HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
            await writer.drain()
            resp_bytes = await reader.read(1024)
            writer.close()
            await writer.wait_closed()
            self.assertIn(b"200 OK", resp_bytes)
            self.assertIn(f'"version": "{ha_bridge.ADDON_VERSION}"'.encode(), resp_bytes)

            # Test /notify validation with empty message
            reader2, writer2 = await asyncio.open_connection("127.0.0.1", 8199)
            payload = json.dumps({"message": ""}).encode("utf-8")
            writer2.write(
                b"POST /notify HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\nContent-Length: "
                + str(len(payload)).encode()
                + b"\r\n\r\n"
                + payload
            )
            await writer2.drain()
            resp2_bytes = await reader2.read(1024)
            writer2.close()
            await writer2.wait_closed()
            self.assertIn(b"400 Bad Request", resp2_bytes)

            # Test /notify with valid message when not connected
            reader3, writer3 = await asyncio.open_connection("127.0.0.1", 8199)
            payload3 = json.dumps({"message": "Garage door opened"}).encode("utf-8")
            writer3.write(
                b"POST /notify HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\nContent-Length: "
                + str(len(payload3)).encode()
                + b"\r\n\r\n"
                + payload3
            )
            await writer3.drain()
            resp3_bytes = await reader3.read(1024)
            writer3.close()
            await writer3.wait_closed()
            self.assertIn(b"503 Service Unavailable", resp3_bytes)

        finally:
            await server.stop()


    async def _post_notify(self, port: int, body: bytes, headers: bytes = b"") -> bytes:
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(
            b"POST /notify HTTP/1.1\r\nHost: x\r\n" + headers
            + b"Content-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body
        )
        await writer.drain()
        resp = await reader.read(1024)
        writer.close()
        await writer.wait_closed()
        return resp

    async def test_notify_requires_token_from_other_hosts(self):
        """Non-loopback callers must present the shared token; loopback is exempt."""
        server = ha_bridge.NotifyHttpServer(port=8198)
        await server.start()
        body = json.dumps({"message": "hello"}).encode("utf-8")
        try:
            with patch("ha_bridge._is_loopback", return_value=False), \
                    patch.dict(os.environ, {"MUSE_NOTIFY_TOKEN": "s3cret"}):
                self.assertIn(b"401 Unauthorized", await self._post_notify(8198, body))
                self.assertIn(b"401 Unauthorized", await self._post_notify(
                    8198, body, b"Authorization: Bearer wrong\r\n"))
                # Authenticated: gets past auth (503 because no Muse session in tests)
                self.assertIn(b"503 Service Unavailable", await self._post_notify(
                    8198, body, b"Authorization: Bearer s3cret\r\n"))
                self.assertIn(b"503 Service Unavailable", await self._post_notify(
                    8198, body, b"X-Muse-Token: s3cret\r\n"))

            # No token configured at all: remote callers are refused, not waved through
            with patch("ha_bridge._is_loopback", return_value=False), \
                    patch.dict(os.environ, {"MUSE_NOTIFY_TOKEN": ""}):
                self.assertIn(b"401 Unauthorized", await self._post_notify(8198, body))

            # Oversized bodies get a clear error instead of a truncated read
            reader, writer = await asyncio.open_connection("127.0.0.1", 8198)
            writer.write(b"POST /notify HTTP/1.1\r\nContent-Length: 999999\r\n\r\n")
            await writer.drain()
            self.assertIn(b"413", await reader.read(1024))
            writer.close()
            await writer.wait_closed()
        finally:
            await server.stop()


class _FakeHttpResponse:
    """Minimal urllib response double: body bytes + headers + context manager."""

    def __init__(self, body: str, content_type: str = "text/plain"):
        self._body = body.encode("utf-8")
        self.headers = {"Content-Type": content_type}

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _urlopen_plain_text(body: str, content_type: str = "text/plain"):
    return patch("ha_bridge.urllib.request.urlopen", return_value=_FakeHttpResponse(body, content_type))


class TestHaApiCallDecoding(unittest.TestCase):
    """ha_api_call decoding contract, exercised through the real HTTP helper.

    The Home Assistant ``template`` endpoint returns plain text; JSON decoding
    is selected by the response Content-Type. Mock HTTP responses, not
    ha_api_call itself.
    """

    def setUp(self):
        ha_bridge._area_cache = None
        ha_bridge._area_cache_time = 0.0
        ha_bridge.install_ha_tools()
        self.executor = Executor(MagicMock(uid=1000, gid=1000, name="muse"))

    def test_template_plain_text_returned_verbatim(self):
        """Template values such as on, prose, and 23.5 return unchanged text."""
        for rendered in ["on", "It is Tuesday!", "23.5"]:
            with self.subTest(rendered=rendered), _urlopen_plain_text(rendered):
                res = ha_bridge.ha_api_call("template", method="POST", data={"template": "{{ x }}"})
                self.assertEqual(res, rendered)
                self.assertIsInstance(res, str)

    def test_render_template_command_returns_text(self):
        """homeassistant.render_template surfaces the raw rendered text."""
        with _urlopen_plain_text("It is Tuesday!"):
            res = self.executor.run("homeassistant.render_template", {"template": "{{ x }}"})
        self.assertTrue(res.get("ok"))
        self.assertEqual(res.get("payload", {}).get("rendered"), "It is Tuesday!")

    def test_json_endpoint_still_parsed(self):
        """Endpoints served as application/json are parsed as before."""
        body = '[{"entity_id": "light.kitchen", "state": "on", "attributes": {}}]'
        with _urlopen_plain_text(body, content_type="application/json"):
            res = ha_bridge.ha_api_call("states", method="GET")
        self.assertEqual(res, [{"entity_id": "light.kitchen", "state": "on", "attributes": {}}])

    def test_json_content_type_with_invalid_body_returns_text(self):
        """A JSON Content-Type with an unparseable body degrades to raw text."""
        with _urlopen_plain_text("not json at all", content_type="application/json"):
            res = ha_bridge.ha_api_call("states", method="GET")
        self.assertEqual(res, "not json at all")

    def test_http_error_returns_error_dict(self):
        """HTTP errors (e.g. 401) still surface as an error dict through the helper."""
        http_err = urllib.error.HTTPError(
            url="http://supervisor/core/api/template",
            code=401,
            msg="Unauthorized",
            hdrs={},
            fp=io.BytesIO(b"Unauthorized"),
        )
        with patch("ha_bridge.urllib.request.urlopen", side_effect=http_err):
            res = ha_bridge.ha_api_call("template", method="POST", data={"template": "{{ x }}"})
        self.assertIsInstance(res, dict)
        self.assertIn("error", res)
        self.assertIn("401", res["error"])

        # Also through the render_template command path
        with patch("ha_bridge.urllib.request.urlopen", side_effect=http_err):
            cmd = self.executor.run("homeassistant.render_template", {"template": "{{ x }}"})
        self.assertFalse(cmd.get("ok"))

    def test_area_discovery_decodes_json_template_explicitly(self):
        """Area discovery intentionally renders JSON and decodes the text itself."""
        template_json = (
            '[{"area_id": "kitchen", "name": "Kitchen", '
            '"entities": ["light.k1", "light.k2"]}]'
        )
        with _urlopen_plain_text(template_json):
            areas = ha_bridge.get_areas_registry(force_refresh=True)
        self.assertEqual(len(areas), 1)
        self.assertEqual(areas[0]["area_id"], "kitchen")
        self.assertEqual(areas[0]["entities"], ["light.k1", "light.k2"])

    def test_empty_body_returns_empty_dict(self):
        """Existing empty-body behavior is preserved."""
        with _urlopen_plain_text(""):
            res = ha_bridge.ha_api_call("template", method="POST", data={"template": ""})
        self.assertEqual(res, {})


if __name__ == "__main__":
    unittest.main()

"""Exercise the C# game codec and Python adapter together with temporary storage."""

import os
import subprocess
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))

from ship_bridge import Bridge, BridgeError, Configuration, now_ms  # noqa: E402

SHIP = "819900000007000001"
STATION = "819900000007000002"
SHIP_NAME = 'R&D <display> "lamp" œ 🚀'


class WireInterop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = tempfile.TemporaryDirectory(prefix="se-ship-wire-")
        cls.addClassCleanup(scratch.cleanup)
        cls.temporary = Path(scratch.name)
        cls.env = dict(os.environ, DOTNET_CLI_HOME=str(cls.temporary), DOTNET_NOLOGO="1",
                       DOTNET_ADD_GLOBAL_TOOLS_TO_PATH="false", MSBuildEnableWorkloadResolver="false")
        output = cls.temporary / "fixture"
        subprocess.run(
            ["dotnet", "build", str(ROOT / "tools" / "wire-fixture" / "WireFixture.csproj"),
             "--artifacts-path", str(cls.temporary / "artifacts"), "--output", str(output),
             "--verbosity", "quiet"],
            check=True, env=cls.env, timeout=60,
        )
        cls.fixture = output / "WireFixture.dll"

    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir=self.temporary)
        self.addCleanup(directory.cleanup)
        self.storage = Path(directory.name)

    def run_host(self, operation, *arguments):
        subprocess.run(
            ["dotnet", str(self.fixture), operation, str(self.storage), *arguments],
            check=True, env=self.env, timeout=5,
        )

    def test_adapter_lists_switches_and_receives_native_outcomes(self):
        self.run_host("advertise")
        adapter = Bridge(Configuration(self.storage))
        self.addCleanup(adapter.close)
        self.wait_until(lambda: (self.storage / "contact.xml").is_file(), "adapter contact")
        self.run_host("connect")
        state = self.wait_for_state(adapter, "0", 7)
        self.assertEqual(state["status"], "no_selection")
        self.assertEqual(state["access"], "off")
        self.assertNotIn("name", state)

        write = {"block_ids": ["9223372036854775807", "-1"], "property": "enabled", "value": True}
        with self.assertRaises(BridgeError) as no_selection:
            adapter.call("set_property", {**write, "selection_revision": 7})
        self.assertEqual(no_selection.exception.payload["code"], "no_selection")

        with ThreadPoolExecutor(max_workers=1) as dispatch:
            listing = dispatch.submit(adapter.call, "list_ships", {})
            self.wait_for_request("1")
            self.run_host("list")
            catalog = listing.result(timeout=3)
            self.assertEqual(catalog["selection_revision"], 7)
            self.assertEqual([(ship["interface_id"], ship["name"], ship["ship_or_station"])
                              for ship in catalog["ships"]],
                             [(SHIP, SHIP_NAME, "ship"), (STATION, "Refinery Station", "station")])

            select = dispatch.submit(adapter.call, "select_ship", {"interface_id": SHIP, "selection_revision": 7})
            self.wait_for_request("2")
            self.run_host("answer-selection", SHIP)
            self.assertEqual(select.result(timeout=3), {"interface_id": SHIP, "selection_revision": 8})
            with self.assertRaises(BridgeError) as updating:
                adapter.call("get_ship_status", {})
            self.assertEqual(updating.exception.payload["code"], "selection_updating")
            self.run_host("publish-selection", SHIP)
            first = self.wait_for_state(adapter, SHIP, 8)
            self.assertEqual(first["name"], SHIP_NAME)
            self.assertEqual(first["access"], "on")

            switch = dispatch.submit(adapter.call, "select_ship", {"interface_id": STATION, "selection_revision": 8})
            self.wait_for_request("3")
            self.run_host("publish-selection", STATION)
            self.wait_until(lambda: adapter._active().interface == STATION, "station snapshot before its acknowledgement")
            self.run_host("answer-selection", STATION)
            self.assertEqual(switch.result(timeout=3), {"interface_id": STATION, "selection_revision": 9})
            second = self.wait_for_state(adapter, STATION, 9)
            self.assertEqual(second["name"], "Refinery Station")
            self.assertEqual(second["access"], "on")
            with self.assertRaises(BridgeError) as stale_revision:
                adapter.call("set_property", {**write, "selection_revision": 8})
            self.assertEqual(stale_revision.exception.payload["code"], "selection_changed")

            result = dispatch.submit(adapter.call, "set_property", {**write, "selection_revision": 9})
            self.wait_for_request("4")
            self.run_host("answer-lights")
            lights = result.result(timeout=3)
            self.assertEqual((lights["command_id"], lights["status"], lights["requested_enabled"]), ("4", "completed", True))
            self.assertEqual([(block["block_id"], block["enabled"], block["working"]) for block in lights["targets"]],
                             [(block_id, True, True) for block_id in write["block_ids"]])

            production = dispatch.submit(adapter.call, "queue_components", {
                "assembler_id": "456", "component": "SteelPlate", "quantity": 20, "selection_revision": 9,
            })
            self.wait_for_request("5")
            self.run_host("answer-queue")
            queue = production.result(timeout=3)
            self.assertEqual((queue["command_id"], queue["status"], queue["requested_units"]), ("5", "accepted", 20))
            self.assertEqual((queue["queue_observation"], queue["delivery"]), ("appended", "unverified"))

        request = self.storage / "request.xml"
        valid = request.read_text(encoding="utf-8")
        for invalid in (
            '<!DOCTYPE request [<!ENTITY x "injected">]>' + valid,
            valid[:-1],
            valid.replace('version="3"', 'version="2"'),
            valid.replace('version="3"', 'version="3" approval="true"'),
            valid.replace('version="3"', 'version="3" version="3"'),
        ):
            with self.subTest(xml=invalid):
                request.write_text(invalid, encoding="utf-8")
                self.run_host("check-rejection")

    def test_adapter_does_not_contact_a_world_without_authorized_interfaces(self):
        self.run_host("unavailable")
        adapter = Bridge(Configuration(self.storage))
        self.addCleanup(adapter.close)

        def find_off_state():
            try:
                adapter.call("list_ships", {})
            except BridgeError as error:
                if error.payload["code"] == "offline":
                    return False
                self.assertEqual(error.payload["code"], "access_denied")
                return True
            self.fail("The unavailable world accepted remote ship browsing")

        self.wait_until(find_off_state, "a snapshot with all interfaces off")
        self.assertFalse((self.storage / "contact.xml").exists())
        self.assertFalse((self.storage / "request.xml").exists())

    def test_code_and_scope_fields_are_rejected_in_contact(self):
        fields = {
            "version": "3", "session": "ca" + "0" * 29 + "1", "client": "ab" * 16,
            "sequence": "1", "expires": str(now_ms() + 3000),
        }
        for extra in ({"code": "012345"}, {"interface": SHIP}, {"revision": "7"}):
            with self.subTest(extra=extra):
                contact = ET.Element("contact", {**fields, **extra})
                ET.ElementTree(contact).write(self.storage / "contact.xml", encoding="utf-8")
                self.run_host("check-contact-rejection")

    def wait_for_state(self, adapter, interface, revision):
        def find():
            try:
                state = adapter.call("get_ship_status", {})
            except BridgeError as error:
                if error.payload["code"] not in {"offline", "connecting", "selection_updating"}:
                    raise
                return None
            if state["interface_id"] == interface and state["selection_revision"] == revision:
                return state
            return None

        return self.wait_until(find, f"interface {interface} at revision {revision}")

    def wait_for_request(self, request_id):
        def find():
            try:
                return ET.parse(self.storage / "request.xml").getroot().get("id") == request_id
            except (FileNotFoundError, ET.ParseError):
                return False

        self.wait_until(find, f"request {request_id}")

    def wait_until(self, find, description):
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            result = find()
            if result:
                return result
            time.sleep(0.01)
        self.fail(f"Timed out waiting for {description}")


if __name__ == "__main__":
    unittest.main()

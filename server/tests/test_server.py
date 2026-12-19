import io
import json
import os
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from serve import Server
from ship_tools import TOOLS, InvalidArguments
from ship_bridge import (
    MAX_INPUT,
    MAX_OUTPUT,
    BadRecord,
    Bridge,
    BridgeError,
    Configuration,
    LegacyConfiguration,
    ADAPTER_VERSION,
    Snapshot,
    acquire_lock,
    now_ms,
    write_record,
)


SERVER = Path(__file__).resolve().parents[1] / "serve.py"
SESSION = "e" * 32
INITIALIZE = {
    "jsonrpc": "2.0", "id": 1, "method": "initialize",
    "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "tests"}},
}
INITIALIZED = {"jsonrpc": "2.0", "method": "notifications/initialized"}


def request(method, params=None, request_id=2):
    return {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params or {}}


def call(name, arguments=None, request_id=2):
    return request("tools/call", {"name": name, "arguments": arguments or {}}, request_id)


def payload(response):
    return json.loads(response["result"]["content"][0]["text"])


def state_record(sequence, **updates):
    fields = {
        "version": "3", "session": SESSION, "interface": "0", "revision": "1", "sequence": str(sequence),
        "tick": str(sequence * 60), "sampled": str(now_ms()), "paired": "false", "access": "off",
        "client": "", "available": "true",
    }
    data = updates.pop("data", {})
    fields.update(updates)
    state = ET.Element("state", fields)
    ET.SubElement(state, "data").text = json.dumps(data)
    return state


class GameFixture:
    def __init__(self, path, status=None, contact_timeout=None):
        self.path = path
        self.session = SESSION
        # Like the mod: without contact from the paired adapter for this long, start a new unpaired session.
        self.contact_timeout = contact_timeout
        self.last_contact = 0
        self.contact_sequence = 0
        self.status = status or {}
        self._stop = False
        self._paused = False
        self._accept = True
        self.requests = []
        self.sequence = 0
        self.contacts = []
        self.client = ""
        self.interface = "0"
        self.revision = 1
        self.enabled_interfaces = {
            "47": ("Scout", "ship"),
            "48": ("Outpost", "station"),
        }
        self.lights = {"12": True, "13": True}
        self.properties = {}
        self.programs = {"70": ""}
        self.custom_data = {}
        self.staged = {}
        self.max_request = 0
        self.queue = []
        self.commands = {}
        self.actions = []
        self.rescope_before_command_ack = False
        self.thread = threading.Thread(target=self.run, daemon=True)

    def publish(self):
        self.sequence += 1
        name, _ = self.enabled_interfaces.get(self.interface, ("", ""))
        data = {"name": name, **self.status} if self.interface == "47" else {"name": name} if name else {}
        state = state_record(
            self.sequence, client=self.client, paired="true" if self.client else "false",
            interface=self.interface, revision=str(self.revision), access="on" if name else "off", data=data,
            available="true" if self.enabled_interfaces else "false", session=self.session,
        )
        filename = "state-a.xml" if self.sequence % 2 else "state-b.xml"
        write_record(self.path / filename, state)

    def run(self):
        while not self._stop:
            contact = None if self._paused else self.read("contact.xml")
            if (contact is not None and contact.get("session") == self.session
                    and (not self.client or contact.get("client") == self.client)
                    and int(contact.get("sequence")) > self.contact_sequence):
                if not self.client:
                    self.contacts.append(contact.attrib)
                    self.client = contact.get("client")
                self.contact_sequence = int(contact.get("sequence"))
                self.last_contact = time.monotonic()
            if (self.contact_timeout is not None and self.client
                    and time.monotonic() - self.last_contact > self.contact_timeout):
                self.session = uuid.uuid4().hex
                self.client, self.interface, self.contact_sequence = "", "0", 0
            self.publish()
            operation = self.read("request.xml")
            try:
                self.max_request = max(self.max_request, (self.path / "request.xml").stat().st_size)
            except OSError:
                pass
            if operation is not None and (
                not self.requests or (operation.get("client"), operation.get("id"))
                != (self.requests[-1].get("client"), self.requests[-1].get("id"))
            ):
                self.requests.append(operation)
                if self._accept:
                    self.reply(operation)
            time.sleep(0.01)

    def reply(self, request):
        fields = {key: value for key, value in request.attrib.items() if key != "action"}
        result = ET.Element("result", fields, status="ok")
        action = request.get("action")
        command_id = request.get("id")
        args = {arg.get("name"): arg for arg in request}
        data = {"action": action}
        if action == "list_ships":
            data = {
                "ships": [
                    {"interface_id": target, "grid_id": str(int(target) + 10), "name": name,
                     "static": kind == "station", "ship_or_station": kind, "access": "on",
                     "current": self.interface == target}
                    for target, (name, kind) in self.enabled_interfaces.items()
                ],
                "selection_revision": self.revision,
            }
        elif action == "select_ship":
            target = args["interface_id"].text
            if target not in self.enabled_interfaces:
                result.set("status", "error")
                data = {"code": "access_denied", "message": "The requested interface is not authorized."}
            else:
                if target != self.interface:
                    self.interface = target
                    self.revision += 1
                data = {"interface_id": target, "selection_revision": self.revision}
        elif action == "set_property" and args["property"].text in ("enabled", "OnOff"):
            ids = [block.text for block in args["block_ids"]]
            value = args["value"].text == "true"
            for block_id in ids:
                self.lights[block_id] = value
            data = {
                "command_id": command_id, "status": "completed",
                "targets": [{"block_id": block_id, "enabled": self.lights[block_id]} for block_id in ids],
            }
            self.commands[command_id] = data
            if self.rescope_before_command_ack:
                # The game re-initializes the same interface after a grid change and the adapter
                # observes the new revision before the acknowledgement of the executed command.
                self.revision += 1
                self.publish()
                time.sleep(0.25)
        elif action == "set_property":
            ids = [block.text for block in args["block_ids"]]
            value = args["value"]
            for block_id in ids:
                self.properties[block_id, args["property"].text] = (value.get("type"), value.text)
            data = {"command_id": command_id, "status": "completed",
                    "targets": [{"block_id": block_id, "value": value.text, "status": "completed"} for block_id in ids]}
            self.commands[command_id] = data
        elif action == "apply_action":
            ids = [block.text for block in args["block_ids"]]
            parameters = [value.text or "" for value in args["parameters"]] if "parameters" in args else None
            self.actions.append((args["action"].text, parameters))
            data = {"command_id": command_id, "status": "accepted", "action": args["action"].text,
                    "targets": [{"block_id": block_id, "status": "applied"} for block_id in ids]}
        elif action == "get_block_controls":
            data = {"block_id": args["block_id"].text, "properties": [
                {"id": "OnOff", "type": "Boolean", "value": True},
                {"id": "Radius", "type": "Single", "value": 2.0, "minimum": 1.0, "maximum": 10.0},
            ], "actions": [{"id": "OnOff_On", "name": "On", "enabled": True}], "truncated": False}
        elif action == "stage_text":
            parts = self.staged.setdefault(args["upload_id"].text, {})
            parts[int(args["part"].text)] = args["text"].text or ""
            data = {"command_id": command_id, "status": "accepted", "received_parts": len(parts),
                    "parts": int(args["parts"].text)}
        elif action == "write_text":
            parts = self.staged.pop(args["upload_id"].text, {})
            text = "".join(parts[index] for index in sorted(parts))
            complete = (len(parts) == int(args["parts"].text)
                        and len(text.encode("utf-16-le")) // 2 == int(args["length"].text))
            target = self.programs if args["field"].text == "program" else self.custom_data
            if complete:
                target[args["block_id"].text] = text
            data = {"command_id": command_id, "status": "completed" if complete else "rejected",
                    "length": len(text), "compiled": complete, "detailed_info": ""}
        elif action == "read_program":
            block_id = args["block_id"].text
            data = {"block_id": block_id, "code": self.programs.get(block_id, ""),
                    "custom_data": self.custom_data.get(block_id, ""), "running": False, "detailed_info": "Ready"}
        elif action == "run_program":
            argument = args["argument"].text if "argument" in args and args["argument"].text else ""
            data = {"command_id": command_id, "status": "completed", "ran": True,
                    "detailed_info": "Echo: " + argument}
        elif action == "read_custom_data":
            block_id = args["block_id"].text
            text = self.custom_data.get(block_id, "")
            data = {"block_id": block_id, "custom_data": text, "length": len(text), "truncated": False}
        elif action == "list_recipes":
            data = {"assembler_id": args["assembler_id"].text, "recipes": [
                {"blueprint": "MyObjectBuilder_BlueprintDefinition/SteelPlate", "item": "SteelPlate",
                 "results": [{"item_type": "MyObjectBuilder_Component/SteelPlate", "amount": "1"}]},
            ], "total": 1, "next_cursor": None}
        elif action == "remove_queue_items":
            removed = list(self.queue) if "all" in args else [self.queue[0]]
            self.queue = [] if "all" in args else self.queue[1:]
            data = {"command_id": command_id, "status": "completed", "removed_lines": len(removed),
                    "queue_size": len(self.queue)}
        elif action == "queue_components":
            count = int(args["quantity"].text)
            self.queue.append((args["component"].text, count))
            data = {"command_id": command_id, "status": "accepted", "requested_units": count}
            self.commands[command_id] = data
        elif action == "transfer_items":
            amount = args["amount"].text
            data = {"command_id": command_id, "status": "completed", "requested_amount": amount,
                    "attempted_amount": amount, "source_decrease": amount, "destination_increase": amount,
                    "unit": args["unit"].text, "observed_moved": amount}
            self.commands[command_id] = data
        elif action == "get_command_status":
            observed = args["command_id"].text
            data = self.commands.get(observed, {"command_id": observed, "status": "unknown"})
        ET.SubElement(result, "data").text = json.dumps(data)
        self.write_result(result)

    def write_result(self, result):
        # The game may write results up to MAX_OUTPUT; write_record enforces the adapter's input limit.
        content = ET.tostring(result, encoding="utf-8")
        assert len(content) <= MAX_OUTPUT
        temporary = self.path / ".fixture-result"
        temporary.write_bytes(content)
        os.replace(temporary, self.path / "result.xml")

    def read(self, filename):
        try:
            return ET.fromstring((self.path / filename).read_bytes())
        except (OSError, ET.ParseError):
            return None

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self._stop = True
        self.thread.join()


def wait_for(predicate, seconds=2):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("timed out waiting for fixture")


def process_alive(pid):
    if os.name == "nt":
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32")
        handle = kernel32.OpenProcess(0x00100000, False, pid)
        if not handle:
            return False
        try:
            return kernel32.WaitForSingleObject(handle, 0) != 0
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def has_scope(bridge, interface="0"):
    try:
        return bridge.call("get_ship_status", {}).get("interface_id") == interface
    except BridgeError:
        return False


class McpTests(unittest.TestCase):
    def setUp(self):
        self.server = Server(Bridge())

    def initialize(self):
        response = self.server.handle(INITIALIZE)
        self.assertEqual(response["result"]["protocolVersion"], "2025-11-25")
        self.assertIsNone(self.server.handle(INITIALIZED))

    def test_stdio_discovery_works_without_game(self):
        requests = [INITIALIZE, INITIALIZED, request("tools/list"), call("get_ship_status", request_id=3)]
        raw = "".join(json.dumps(value) + "\n" for value in requests).encode("utf-8")
        process = subprocess.run([sys.executable, "-B", str(SERVER)], input=raw, capture_output=True, check=True)
        initialized, discovered, status = map(json.loads, process.stdout.splitlines())
        self.assertEqual(process.stderr, b"")
        self.assertEqual(initialized["result"]["capabilities"], {"tools": {"listChanged": False}})
        tools = {item["name"] for item in discovered["result"]["tools"]}
        self.assertEqual(tools, {
            "get_ship_status", "list_blocks", "get_block", "list_inventory", "get_production_queue",
            "get_command_status", "list_ships", "select_ship", "set_property", "queue_components",
            "get_block_controls", "apply_action", "read_program", "write_program", "write_custom_data",
            "run_program", "read_custom_data", "list_recipes", "remove_queue_items", "transfer_items",
        })
        schemas = json.dumps(discovered["result"]["tools"])
        self.assertNotIn("multiline", schemas)
        self.assertEqual(payload(status)["code"], "offline")
        self.assertTrue(status["result"]["isError"])

    def test_invalid_framing_and_duplicate_properties(self):
        incoming = io.BytesIO(b'{"jsonrpc":"2.0","id":9,"id":2,"method":"ping"}\n[]\n')
        outgoing = io.BytesIO()
        self.server.serve(incoming, outgoing)
        duplicated, batch = map(json.loads, outgoing.getvalue().splitlines())
        self.assertEqual(duplicated["error"]["code"], -32700)
        self.assertEqual(batch["error"]["code"], -32600)

    def test_explicit_tool_contract(self):
        self.initialize()
        bad_arguments = self.server.handle(call("list_blocks", {"page_size": True}))
        self.assertEqual(payload(bad_arguments)["code"], "invalid_arguments")
        forged_confirmation = self.server.handle(call("set_property", {
            "block_ids": ["12"], "property": "enabled", "value": False, "selection_revision": 1, "confirmed": True,
        }))
        self.assertEqual(payload(forged_confirmation)["code"], "invalid_arguments")
        not_a_ship_id = self.server.handle(call("select_ship", {"interface_id": "0", "selection_revision": 1}))
        self.assertEqual(payload(not_a_ship_id)["code"], "invalid_arguments")
        unknown = self.server.handle(call("raw_action"))
        self.assertEqual(unknown["error"]["code"], -32602)

    def test_status_reports_the_adapter_version(self):
        self.assertRegex(ADAPTER_VERSION, r"^\d+\.\d+\.\d+$")
        self.assertEqual(self.server.handle(INITIALIZE)["result"]["serverInfo"]["version"], ADAPTER_VERSION)

    def test_approval_hints(self):
        hints = {name: tool.definition(name)["annotations"] for name, tool in TOOLS.items()}
        self.assertTrue(hints["list_blocks"]["readOnlyHint"])
        for name in ("select_ship", "queue_components"):
            self.assertEqual((hints[name]["readOnlyHint"], hints[name]["destructiveHint"]), (False, False))
        for name in ("set_property", "apply_action", "write_program", "write_custom_data", "run_program",
                     "remove_queue_items", "transfer_items"):
            self.assertEqual((hints[name]["readOnlyHint"], hints[name]["destructiveHint"]), (False, True))

    def test_action_ids_from_the_game_are_accepted(self):
        tool = TOOLS["apply_action"]
        for action in ("OnOff_On", r"Textures\Models\Emotes\Neutral.dds", "Emote Happy", "x" * 64):
            with self.subTest(action=action):
                tool.validate({"block_ids": ["12"], "action": action, "selection_revision": 1})
        for action in ("", " Open", "Open ", "x" * 65, "Open\nClose"):
            with self.subTest(action=action):
                with self.assertRaises(InvalidArguments):
                    tool.validate({"block_ids": ["12"], "action": action, "selection_revision": 1})

    def test_line_breaks_only_in_text_fields(self):
        self.initialize()
        cases = [
            ("list_blocks", {"name": "Door\n1"}),
            ("set_property", {"block_ids": ["12"], "property": "On\nOff", "value": True, "selection_revision": 1}),
            ("write_program", {"block_id": "70", "code": "void Main() {\u0001}", "selection_revision": 1}),
            ("set_property", {"block_ids": ["12"], "property": "Radius", "value": float("nan"),
                              "selection_revision": 1}),
        ]
        for name, arguments in cases:
            with self.subTest(name=name, arguments=arguments):
                self.assertEqual(payload(self.server.handle(call(name, arguments)))["code"], "invalid_arguments")

    def test_old_client_negotiation(self):
        old = {**INITIALIZE, "params": {**INITIALIZE["params"], "protocolVersion": "2024-11-05"}}
        response = self.server.handle(old)
        self.assertEqual(response["result"]["protocolVersion"], "2024-11-05")


class FileTransportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        handover = patch("ship_bridge.HANDOVER_SECONDS", 4.0)
        handover.start()
        self.addCleanup(handover.stop)

    def bridge(self):
        bridge = Bridge(Configuration(self.path))
        self.addCleanup(bridge.close)
        return bridge

    def select(self, bridge, target="47"):
        status = bridge.call("get_ship_status", {})
        selected = bridge.call("select_ship", {"interface_id": target, "selection_revision": status["selection_revision"]})
        wait_for(lambda: has_scope(bridge, target))
        return selected["selection_revision"]

    def connect_and_select(self, bridge):
        wait_for(lambda: has_scope(bridge))
        self.assertEqual(self.select(bridge), 2)

    def test_world_configuration_only(self):
        config = self.path / "local-settings.json"
        data = {"storage_path": str(self.path)}
        config.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(Configuration.read(config), Configuration(self.path))
        for field, value in (("pairing_code", "012345"), ("management_tools", False), ("enable_experimental_cargo", True)):
            with self.subTest(field=field):
                config.write_text(json.dumps({**data, field: value}), encoding="utf-8")
                with self.assertRaises(LegacyConfiguration):
                    Configuration.read(config)
        process = subprocess.run(
            [sys.executable, "-B", str(SERVER), "--config", str(config)], stdin=subprocess.DEVNULL,
            capture_output=True,
        )
        self.assertEqual(process.returncode, 2)
        self.assertEqual(process.stdout, b"")
        self.assertIn(b"only storage_path", process.stderr)

    def test_enabled_ships_and_direct_light_and_queue_operations(self):
        with GameFixture(self.path, {"description": "< untrusted name >"}) as game:
            bridge = self.bridge()
            wait_for(lambda: has_scope(bridge))
            self.assertEqual(
                set(game.contacts[0]), {"version", "session", "client", "sequence", "expires"},
            )
            neutral = bridge.call("get_ship_status", {})
            self.assertEqual(neutral["status"], "no_selection")
            self.assertNotIn("description", neutral)
            with self.assertRaises(BridgeError) as no_selection:
                bridge.call("get_block", {"block_id": "12"})
            self.assertEqual(no_selection.exception.payload["code"], "no_selection")
            scopes = bridge.call("list_ships", {})
            self.assertEqual([ship["interface_id"] for ship in scopes["ships"]], ["47", "48"])
            with self.assertRaises(BridgeError) as unauthorized:
                bridge.call("select_ship", {"interface_id": "49", "selection_revision": scopes["selection_revision"]})
            self.assertEqual(unauthorized.exception.payload["code"], "access_denied")
            revision = self.select(bridge)
            status = bridge.call("get_ship_status", {})
            self.assertEqual(status["interface_id"], "47")
            self.assertEqual(status["description"], "< untrusted name >")
            server = Server(bridge)
            server.handle(INITIALIZE)
            server.handle(INITIALIZED)
            inputs = {"block_ids": ["12", "13"], "property": "enabled", "value": False, "selection_revision": revision}
            response = server.handle(call("set_property", inputs))
            lamp = payload(response)
            self.assertEqual(lamp["status"], "completed")
            self.assertEqual(game.lights, {"12": False, "13": False})
            self.assertEqual(payload(server.handle(call("get_command_status", {"command_id": lamp["command_id"]}))), lamp)
            args = {arg.get("name"): arg for arg in game.requests[-2]}
            self.assertEqual(args["value"].text, "false")
            self.assertEqual(args["value"].get("type"), "bool")
            self.assertEqual([child.text for child in args["block_ids"]], ["12", "13"])
            self.assertEqual(args["selection_revision"].get("type"), "int")
            queue = payload(server.handle(call("queue_components", {
                "assembler_id": "30", "component": "SteelPlate", "quantity": 20, "selection_revision": revision,
            })))
            self.assertEqual(queue["status"], "accepted")
            self.assertEqual(game.queue, [("SteelPlate", 20)])
            self.assertEqual(self.select(bridge, "48"), 3)
            station = bridge.call("get_ship_status", {})
            self.assertEqual(station["name"], "Outpost")
            self.assertNotIn("description", station)
            self.assertEqual(station["access"], "on")
            with self.assertRaises(BridgeError) as stale_revision:
                bridge.call("select_ship", {"interface_id": "47", "selection_revision": revision})
            self.assertEqual(stale_revision.exception.payload["code"], "selection_changed")

    def test_full_terminal_control_and_programmable_block_scripts(self):
        with GameFixture(self.path) as game:
            bridge = self.bridge()
            self.connect_and_select(bridge)
            revision = bridge.call("get_ship_status", {})["selection_revision"]
            controls = bridge.call("get_block_controls", {"block_id": "12"})
            self.assertEqual([item["id"] for item in controls["properties"]], ["OnOff", "Radius"])

            radius = bridge.call("set_property", {
                "block_ids": ["12"], "property": "Radius", "value": 2.5, "selection_revision": revision,
            })
            self.assertEqual(radius["status"], "completed")
            self.assertEqual(game.properties["12", "Radius"], ("string", "2.5"))
            bridge.call("set_property", {
                "block_ids": ["12", "13"], "property": "Color", "value": "#FF8000", "selection_revision": revision,
            })
            self.assertEqual(game.properties["13", "Color"], ("string", "#FF8000"))
            bridge.call("set_property", {
                "block_ids": ["12"], "property": "BlinkLength", "value": 40, "selection_revision": revision,
            })
            self.assertEqual(game.properties["12", "BlinkLength"], ("int", "40"))
            applied = bridge.call("apply_action", {
                "block_ids": ["12"], "action": "OnOff_On", "selection_revision": revision,
            })
            self.assertEqual(applied["status"], "accepted")

            line = 'Echo("<status> & \'ok\'\t🚀");\r\n'
            code = "public void Main(string argument) {\n" + line * 1600 + "}\n"
            written = bridge.call("write_program", {"block_id": "70", "code": code, "selection_revision": revision})
            self.assertEqual(written["status"], "completed")
            self.assertGreater(written["parts"], 1)
            stored = code.replace("\r\n", "\n")
            self.assertEqual(game.programs["70"], stored)
            self.assertLessEqual(game.max_request, MAX_INPUT)
            self.assertEqual(bridge.call("read_program", {"block_id": "70"})["code"], stored)

            config = "[Settings]\nSpeed=2\n"
            bridge.call("write_custom_data", {"block_id": "70", "text": config, "selection_revision": revision})
            self.assertEqual(game.custom_data["70"], config)
            empty = bridge.call("write_program", {"block_id": "70", "code": "", "selection_revision": revision})
            self.assertEqual((empty["status"], empty["parts"], game.programs["70"]), ("completed", 1, ""))

            ran = bridge.call("run_program", {"block_id": "70", "argument": "dock", "selection_revision": revision})
            self.assertEqual((ran["status"], ran["detailed_info"]), ("completed", "Echo: dock"))

    def test_old_selection_revision_blocks_a_write(self):
        with GameFixture(self.path) as game:
            bridge = self.bridge()
            self.connect_and_select(bridge)
            self.select(bridge, "48")
            with self.assertRaises(BridgeError) as error:
                bridge.call("queue_components", {"selection_revision": 2})
            self.assertEqual(error.exception.payload["code"], "selection_changed")
            self.assertEqual(len(game.requests), 2)
            self.assertFalse(game.queue)

    def test_selection_ack_hides_the_prior_scope_until_publication(self):
        bridge = self.bridge()
        write_record(self.path / "state-a.xml", state_record(
            1, paired="true", client=bridge.client, interface="47", access="on", data={"name": "Scout"},
        ))
        wait_for(lambda: has_scope(bridge, "47"))
        with ThreadPoolExecutor(max_workers=1) as dispatch:
            pending = dispatch.submit(bridge.call, "select_ship", {"interface_id": "48", "selection_revision": 1})
            request_path = self.path / "request.xml"
            wait_for(request_path.is_file)
            operation = ET.parse(request_path).getroot()
            fields = {key: value for key, value in operation.attrib.items() if key != "action"}
            result = ET.Element("result", fields, status="ok")
            ET.SubElement(result, "data").text = '{"interface_id":"48","selection_revision":2}'
            write_record(self.path / "result.xml", result)
            self.assertEqual(pending.result(timeout=3), {"interface_id": "48", "selection_revision": 2})
        with self.assertRaises(BridgeError) as updating:
            bridge.call("get_ship_status", {})
        self.assertEqual(updating.exception.payload["code"], "selection_updating")
        write_record(self.path / "state-b.xml", state_record(
            2, paired="true", client=bridge.client, interface="48", revision="2", access="on",
            data={"name": "Outpost"},
        ))
        wait_for(lambda: has_scope(bridge, "48"))
        self.assertEqual(bridge.call("get_ship_status", {})["name"], "Outpost")

    def test_incomplete_oversized_and_unexpected_xml(self):
        path = self.path / "state-a.xml"
        for invalid in (
            b"<state",
            b"<!DOCTYPE state [<!ENTITY x SYSTEM 'file:///local'>]><state>&x;</state>",
            b"<!-- ignored by some XML parsers --><state/>",
            b'<?xml version="1.0"?><state/>',
            b"x" * (MAX_OUTPUT + 1),
        ):
            path.write_bytes(invalid)
            with self.assertRaises(BadRecord):
                Snapshot.read(path)
        record = state_record(1, unexpected="true")
        write_record(path, record)
        with self.assertRaises(BadRecord):
            Snapshot.read(path)
        path.write_bytes(ET.tostring(state_record(1)).replace(b"<state ", b'<state xmlns:x="urn:extra" '))
        with self.assertRaises(BadRecord):
            Snapshot.read(path)
        write_record(path, state_record(1, paired="true", client="f" * 32, interface="47", access="read_only"))
        with self.assertRaises(BadRecord):
            Snapshot.read(path)

    def test_newer_session_takes_over_from_an_idle_adapter(self):
        with GameFixture(self.path, contact_timeout=0.5) as game:
            first = self.bridge()
            self.connect_and_select(first)
            old_client = game.client
            second = self.bridge()
            wait_for(lambda: second._lock_busy)
            started = time.monotonic()
            status = second.call("get_ship_status", {})
            # The new session continues with the ship the earlier session had selected.
            self.assertEqual((status["status"], status["interface_id"], status["adapter_version"]),
                             ("online", "47", ADAPTER_VERSION))
            self.assertTrue(status["selection_restored"])
            self.assertLess(time.monotonic() - started, 6)
            self.assertTrue(second.owner)
            self.assertFalse(first.owner)
            self.assertEqual(game.client, second.client)
            self.assertNotEqual(game.client, old_client)
            ships = second.call("list_ships", {})
            self.assertEqual(len(ships["ships"]), 2)
            # The earlier session gets the ship back, still selected, as soon as it is used again.
            back = first.call("get_ship_status", {})
            self.assertEqual((back["status"], back["interface_id"]), ("online", "47"))
            self.assertTrue(first.owner)
            self.assertFalse(second.owner)
            self.assertEqual(game.client, first.client)

    def test_adapter_that_keeps_the_storage_is_named(self):
        fd = acquire_lock(self.path / "adapter.lock")
        self.addCleanup(os.close, fd)
        write_record(self.path / "adapter-owner.xml", ET.Element(
            "owner", version="3", client="c" * 32, time=str(time.time_ns()), pid="4242",
        ))
        write_record(self.path / "state-a.xml", state_record(2))
        bridge = self.bridge()
        with patch("ship_bridge.HANDOVER_SECONDS", 0.5):
            with self.assertRaises(BridgeError) as error:
                bridge.call("list_ships", {})
        self.assertEqual(error.exception.payload["code"], "storage_in_use")
        self.assertEqual(error.exception.payload["holder_pid"], 4242)
        self.assertTrue((self.path / "adapter-claim.xml").exists())
        self.assertFalse((self.path / "contact.xml").exists())

    def test_adapter_exits_when_its_client_disappears(self):
        config = self.path / "gridmcp.json"
        config.write_text(json.dumps({"storage_path": str(self.path)}), encoding="utf-8")
        # The test keeps the adapter's stdin open, so only the parent check can end it.
        launcher = (
            "import subprocess, sys, time\n"
            "child = subprocess.Popen([sys.executable, '-B', sys.argv[1], '--config', sys.argv[2]],"
            " stdout=subprocess.DEVNULL)\n"
            "print(child.pid, flush=True)\n"
            "time.sleep(60)\n"
        )
        parent = subprocess.Popen(
            [sys.executable, "-c", launcher, str(SERVER), str(config)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        )
        self.addCleanup(parent.stdin.close)
        self.addCleanup(parent.stdout.close)
        child = int(parent.stdout.readline())
        wait_for(lambda: (self.path / "adapter-owner.xml").exists(), seconds=10)
        parent.kill()
        parent.wait()
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and process_alive(child):
            time.sleep(0.2)
        alive = process_alive(child)
        if alive:
            os.kill(child, 9)
        self.assertFalse(alive)
        released = acquire_lock(self.path / "adapter.lock")
        os.close(released)

    def test_snapshot_cannot_be_read_by_another_client(self):
        old_client = "f" * 32
        path = self.path / "state-a.xml"
        write_record(path, state_record(
            2, paired="true", client=old_client, interface="47", access="on", data={"name": "Private"},
        ))
        bridge = self.bridge()
        wait_for(lambda: bridge._state is not None)
        with patch("ship_bridge.HANDOVER_SECONDS", 0.5):
            with self.assertRaises(BridgeError) as error:
                bridge.call("get_ship_status", {})
        # A new owner first waits for the game to drop the other client; it never returns that client's data.
        self.assertEqual(error.exception.payload["code"], "access_denied")
        self.assertNotIn("Private", str(error.exception.payload))
        self.assertFalse((self.path / "contact.xml").exists())

    def test_incompatible_version_stops_connection(self):
        write_record(self.path / "state-a.xml", state_record(2, version="2"))
        bridge = self.bridge()
        wait_for(lambda: bridge._incompatible)
        with self.assertRaises(BridgeError) as error:
            bridge.call("get_ship_status", {})
        self.assertEqual(error.exception.payload["code"], "incompatible_version")
        self.assertFalse((self.path / "contact.xml").exists())

    def test_timeout_does_not_repeat_writes_and_recovers_after_ack(self):
        with GameFixture(self.path) as game:
            bridge = self.bridge()
            self.connect_and_select(bridge)
            order = {"assembler_id": "30", "component": "SteelPlate", "quantity": 20, "selection_revision": 2}
            game._accept = False
            with patch("ship_bridge.ACK_WAIT_SECONDS", 0.18):
                with self.assertRaises(BridgeError) as timeout:
                    bridge.call("queue_components", order)
                self.assertEqual(timeout.exception.payload["code"], "unknown")
                command_id = timeout.exception.payload["command_id"]
                result = ET.Element("result", {
                    key: value for key, value in game.requests[1].attrib.items() if key != "action"
                }, status="ok")
                result_payload = ET.SubElement(result, "data")
                result_payload.text = json.dumps({"command_id": command_id, "status": "accepted"})
                for field, value in (
                    ("session", "f" * 32), ("expires", str(int(result.get("expires")) - 1)), ("version", "2"),
                ):
                    with self.subTest(field=field):
                        original = result.get(field)
                        result.set(field, value)
                        write_record(self.path / "result.xml", result)
                        with self.assertRaises(BridgeError) as ignored:
                            bridge.call("get_command_status", {"command_id": command_id})
                        self.assertEqual(ignored.exception.payload["code"], "unknown")
                        result.set(field, original)
                result_payload.text = json.dumps({"command_id": command_id, "status": "pending_approval"})
                write_record(self.path / "result.xml", result)
                with self.assertRaises(BridgeError) as old_preview:
                    bridge.call("get_command_status", {"command_id": command_id})
                self.assertEqual(old_preview.exception.payload["code"], "unknown")
                self.assertEqual(len(game.requests), 2)
            game.reply(game.requests[1])
            game._accept = True
            result = bridge.call("get_command_status", {"command_id": command_id})
            self.assertEqual(result, {"command_id": command_id, "status": "accepted", "requested_units": 20})
            self.assertEqual(game.queue, [("SteelPlate", 20)])
            self.assertEqual(len(game.requests), 3)

    def test_command_outcome_survives_a_scope_change_before_its_ack(self):
        with GameFixture(self.path) as game:
            bridge = self.bridge()
            self.connect_and_select(bridge)
            game.rescope_before_command_ack = True
            lamp = bridge.call("set_property", {
                "block_ids": ["12"], "property": "enabled", "value": False, "selection_revision": 2,
            })
            self.assertEqual(lamp["status"], "completed")
            self.assertEqual(game.lights["12"], False)
            game.rescope_before_command_ack = False
            self.assertEqual(bridge.call("get_command_status", {"command_id": lamp["command_id"]}), lamp)
            with self.assertRaises(BridgeError) as stale_revision:
                bridge.call("set_property", {
                    "block_ids": ["12"], "property": "enabled", "value": True, "selection_revision": 2,
                })
            self.assertEqual(stale_revision.exception.payload["code"], "selection_changed")

    def test_stale_data_is_never_returned(self):
        bridge = self.bridge()
        write_record(self.path / "state-a.xml", state_record(
            3, paired="true", client=bridge.client, interface="47", access="on",
            data={"name": "Private"}, sampled=str(now_ms() - 3100),
        ))
        wait_for(lambda: bridge._state is not None)
        with self.assertRaises(BridgeError) as error:
            bridge.call("get_ship_status", {})
        self.assertEqual(error.exception.payload["code"], "stale")

    def test_revocation_removes_paired_data_and_new_session_starts_unselected(self):
        bridge = self.bridge()
        write_record(self.path / "state-a.xml", state_record(
            1, paired="true", client=bridge.client, interface="47", access="on", data={"name": "Private"},
        ))
        wait_for(lambda: has_scope(bridge, "47"))
        write_record(self.path / "state-b.xml", state_record(2, available="false", revision="2"))
        wait_for(lambda: not bridge._state.available)
        with self.assertRaises(BridgeError) as error:
            bridge.call("get_ship_status", {})
        self.assertEqual(error.exception.payload["code"], "access_denied")
        self.assertNotIn("Private", str(error.exception.payload))
        with self.assertRaises(BridgeError) as denied:
            bridge.call("set_property", {"block_ids": ["12"], "property": "enabled", "value": False,
                                         "selection_revision": 1})
        self.assertEqual(denied.exception.payload["code"], "access_denied")
        self.assertFalse((self.path / "request.xml").exists())
        next_session = "a" * 32
        write_record(self.path / "state-a.xml", state_record(1, session=next_session))
        wait_for(lambda: (
            (self.path / "contact.xml").exists()
            and ET.parse(self.path / "contact.xml").getroot().get("session") == next_session
        ))
        write_record(self.path / "state-b.xml", state_record(2, session=next_session, paired="true", client=bridge.client))
        wait_for(lambda: has_scope(bridge))
        self.assertEqual(bridge.call("get_ship_status", {})["status"], "no_selection")

    def test_world_reconnects_after_backward_wall_clock_change(self):
        bridge = self.bridge()
        write_record(self.path / "state-a.xml", state_record(
            20, paired="true", client=bridge.client, interface="47", access="on",
        ))
        wait_for(lambda: has_scope(bridge, "47"))
        with patch("ship_bridge.now_ms", return_value=now_ms() - 10_000) as earlier:
            new_session = "b" * 32
            write_record(self.path / "state-b.xml", state_record(
                1, session=new_session, paired="true", client=bridge.client, sampled=str(earlier()),
            ))
            wait_for(lambda: has_scope(bridge))
        wait_for(lambda: bridge._state.session == new_session)
        self.assertIn(SESSION, bridge._retired_sessions)

    def test_cargo_transfers_are_offered(self):
        with GameFixture(self.path) as game:
            bridge = self.bridge()
            self.connect_and_select(bridge)
            server = Server(bridge)
            server.handle(INITIALIZE)
            server.handle(INITIALIZED)
            self.assertIn("transfer_items", server.tools)
            revision = bridge.call("get_ship_status", {})["selection_revision"]
            moved = payload(server.handle(call("transfer_items", {
                "source_block_id": "21", "destination_block_id": "22", "item_type": "MyObjectBuilder_Ore/Iron",
                "stack_id": "7", "amount": "12.5", "unit": "kg", "selection_revision": revision,
            })))
            self.assertEqual(moved["status"], "completed")
            args = {arg.get("name"): arg for arg in game.requests[-1]}
            self.assertEqual((args["amount"].text, args["source_inventory_index"].text), ("12.5", "0"))
            with self.assertRaises(InvalidArguments):
                TOOLS["transfer_items"].validate({
                    "source_block_id": "21", "destination_block_id": "22", "item_type": "Iron", "stack_id": "7",
                    "amount": "1", "unit": "kg", "selection_revision": revision,
                })

    def test_action_parameters_are_typed_for_the_game(self):
        with GameFixture(self.path) as game:
            bridge = self.bridge()
            self.connect_and_select(bridge)
            base = {"block_ids": ["12"], "selection_revision": 2}
            bridge.call("apply_action", TOOLS["apply_action"].validate({**base, "action": "SetRadius", "parameters": [20]}))
            bridge.call("apply_action", TOOLS["apply_action"].validate(
                {**base, "action": "SetColor", "parameters": [255, 0, 0], "number_type": "integer"}))
            bridge.call("apply_action", TOOLS["apply_action"].validate(
                {**base, "action": "SetHudText", "parameters": ["Dock <1> & go"]}))
            bridge.call("apply_action", TOOLS["apply_action"].validate({**base, "action": "OnOff_On"}))
            self.assertEqual(game.actions, [
                ("SetRadius", ["f:20.0"]), ("SetColor", ["i:255", "i:0", "i:0"]),
                ("SetHudText", ["s:Dock <1> & go"]), ("OnOff_On", None),
            ])
            self.assertNotIn("number_type", {arg.get("name") for arg in game.requests[-1]})
            with self.assertRaises(BridgeError) as fraction:
                bridge.call("apply_action", TOOLS["apply_action"].validate(
                    {**base, "action": "SetColor", "parameters": [0.5], "number_type": "integer"}))
            self.assertEqual(fraction.exception.payload["code"], "invalid_arguments")
            for bad in ([], [1, 2, 3, 4, 5], [{"x": 1}], [float("inf")]):
                with self.subTest(parameters=bad):
                    with self.assertRaises(InvalidArguments):
                        TOOLS["apply_action"].validate({**base, "action": "SetRadius", "parameters": bad})

    def test_custom_data_recipes_and_queue_removal(self):
        with GameFixture(self.path) as game:
            bridge = self.bridge()
            self.connect_and_select(bridge)
            bridge.call("write_custom_data", {"block_id": "12", "text": "[Lamp]\nMode=warm", "selection_revision": 2})
            self.assertEqual(bridge.call("read_custom_data", {"block_id": "12"})["custom_data"], "[Lamp]\nMode=warm")
            recipes = bridge.call("list_recipes", TOOLS["list_recipes"].validate({"assembler_id": "30"}))
            self.assertEqual(recipes["recipes"][0]["item"], "SteelPlate")
            for component in ("SteelPlate", "MyObjectBuilder_BlueprintDefinition/Superconductor"):
                bridge.call("queue_components", {"assembler_id": "30", "component": component, "quantity": 2,
                                                  "selection_revision": 2})
            removed = bridge.call("remove_queue_items", {"assembler_id": "30", "queue_id": "1",
                                                         "selection_revision": 2})
            self.assertEqual((removed["status"], game.queue), ("completed", [
                ("MyObjectBuilder_BlueprintDefinition/Superconductor", 2)]))
            cleared = bridge.call("remove_queue_items", {"assembler_id": "30", "all": True, "selection_revision": 2})
            self.assertEqual((cleared["queue_size"], game.queue), (0, []))

    def test_selection_is_restored_after_a_new_game_connection(self):
        with GameFixture(self.path, contact_timeout=0.5) as game:
            bridge = self.bridge()
            self.connect_and_select(bridge)
            self.select(bridge, "48")
            old_session = game.session
            # The world pauses long enough for the game to drop the contact and start a new, unselected session.
            game._paused = True
            wait_for(lambda: game.session != old_session, seconds=3)
            game._paused = False
            wait_for(lambda: bridge._state is not None and bridge._state.session == game.session)
            status = bridge.call("get_ship_status", {})
            self.assertEqual((status["interface_id"], status.get("selection_restored")), ("48", True))
            with self.assertRaises(BridgeError) as stale:
                bridge.call("set_property", {"block_ids": ["12"], "property": "enabled", "value": True,
                                             "selection_revision": 3})
            self.assertEqual(stale.exception.payload["code"], "selection_changed")
            self.assertEqual(stale.exception.payload["selection_revision"], status["selection_revision"])
            self.assertEqual(stale.exception.payload["interface_id"], "48")

    def test_a_new_session_right_after_a_normal_exit_waits_for_the_game(self):
        with GameFixture(self.path, contact_timeout=0.5) as game:
            first = Bridge(Configuration(self.path))
            self.connect_and_select(first)
            first.close()
            # The game still lists the stopped adapter until its contact expires.
            second = self.bridge()
            wait_for(lambda: second._state is not None)
            status = second.call("get_ship_status", {})
            self.assertEqual((status["status"], status["interface_id"]), ("online", "47"))
            self.assertEqual(game.client, second.client)

    def test_nothing_is_restored_when_the_ship_is_gone(self):
        with GameFixture(self.path, contact_timeout=0.5) as game:
            bridge = self.bridge()
            self.connect_and_select(bridge)
            old_session = game.session
            del game.enabled_interfaces["47"]
            game._paused = True
            wait_for(lambda: game.session != old_session, seconds=3)
            game._paused = False
            wait_for(lambda: bridge._state is not None and bridge._state.session == game.session)
            self.assertEqual(bridge.call("get_ship_status", {})["status"], "no_selection")

    @unittest.skipUnless(os.environ.get("SESHIP_TRANSPORT_BENCHMARK") == "1", "opt-in fixture benchmark")
    def test_thousand_file_round_trips(self):
        with GameFixture(self.path) as game:
            bridge = self.bridge()
            self.connect_and_select(bridge)
            samples = []
            for _ in range(1000):
                started = time.monotonic()
                self.assertEqual(bridge.call("list_blocks", {"page_size": 50}), {"action": "list_blocks"})
                samples.append((time.monotonic() - started) * 1000)
            self.assertEqual(len(game.requests), 1001)
            p95 = sorted(samples)[949]
            print(f"Fixture file round trips: {len(samples)}, median {statistics.median(samples):.1f} ms, "
                  f"p95 {p95:.1f} ms")
            self.assertLess(p95, 1000)


if __name__ == "__main__":
    unittest.main()

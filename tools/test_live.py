"""Test discovery, selection and read latency in an offline Space Engineers world."""

import argparse
import json
import math
import queue
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


class LiveProbe:
    def __init__(self, process):
        self.process = process
        self.responses = queue.Queue()
        self.number = 0
        self.reader = threading.Thread(target=self.read_responses, daemon=True)
        self.reader.start()

    def read_responses(self):
        for line in self.process.stdout:
            self.responses.put(line)
        self.responses.put(None)

    def send(self, message):
        data = {"jsonrpc": "2.0", **message}
        self.process.stdin.write(json.dumps(data) + "\n")
        self.process.stdin.flush()

    def call(self, method, params):
        self.number += 1
        self.send({"method": method, "id": self.number, "params": params})
        line = self.responses.get(timeout=8)
        if line is None:
            raise RuntimeError("The MCP process stopped before answering.")
        response = json.loads(line)
        if response.get("id") != self.number:
            raise RuntimeError("Mismatched MCP response ID.")
        if "error" in response:
            raise RuntimeError(response["error"]["message"])
        return response["result"]

    def tool(self, name, arguments=None, *, allow_error=False):
        result = self.call("tools/call", {"name": name, "arguments": arguments or {}})
        data = json.loads(result["content"][0]["text"])
        if result.get("isError") and not allow_error:
            raise RuntimeError(f"{name}: {data.get('code', 'unknown')}")
        return data

    def initialize(self):
        self.call("initialize", {
            "protocolVersion": "2025-11-25",
            "capabilities": {},
            "clientInfo": {"name": "se-ship-live-test", "version": "1.0"},
        })
        self.send({"method": "notifications/initialized"})

    def available(self):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            data = self.tool("list_ships", allow_error=True)
            if data.get("ships"):
                return data
            time.sleep(0.25)
        raise RuntimeError(f"No enabled interfaces appeared ({data.get('code', 'empty catalog')}).")

    def select(self, interface_id):
        catalog = self.available()
        if not any(ship["interface_id"] == interface_id for ship in catalog["ships"]):
            raise RuntimeError("The requested interface is absent from the authorized catalog.")
        selected = self.tool("select_ship", {
            "interface_id": interface_id, "selection_revision": catalog["selection_revision"],
        })
        if selected["interface_id"] != interface_id:
            raise RuntimeError("The selection acknowledgement names a different interface.")
        observation = self.ready(interface_id)
        if observation["selection_revision"] != selected["selection_revision"]:
            raise RuntimeError("Game status disagrees with the selection acknowledgement.")
        return observation

    def ready(self, interface_id=None):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            data = self.tool("get_ship_status", allow_error=True)
            if data.get("coverage") == "ready" and (interface_id is None or data.get("interface_id") == interface_id):
                return data
            time.sleep(0.25)
        raise RuntimeError(f"Game never reported ready ({data.get('code', data.get('coverage', 'unknown'))}).")

    def verify_reads(self, count):
        initial = self.ready()
        revision = initial["selection_revision"]
        rows = self.tool("list_blocks", {"page_size": 5})["blocks"]
        if not rows or any(row["selection_revision"] != revision for row in rows):
            raise RuntimeError("The selected block page is empty or belongs to a different revision.")
        if self.tool("get_block", {"block_id": rows[0]["block_id"]})["block_id"] != rows[0]["block_id"]:
            raise RuntimeError("Block identity changed during the smoke test.")
        samples = []
        for _ in range(count):
            start = time.perf_counter()
            page = self.tool("list_blocks", {"page_size": 1})
            samples.append((time.perf_counter() - start) * 1000)
            if page["selection_revision"] != revision or not page["blocks"]:
                raise RuntimeError("The selection or block index changed during measurement.")
        samples.sort()
        print(f"{count} live reads, median {statistics.median(samples):.1f} ms, "
              f"p95 {samples[math.ceil(0.95 * count) - 1]:.1f} ms, "
              f"{initial['counts']['blocks']} accessible blocks", flush=True)
        return revision

    def verify_switch(self, next_interface, first_revision):
        old_page = self.tool("list_blocks", {"page_size": 1})
        if not old_page.get("next_cursor"):
            raise RuntimeError("Use a first ship with at least two accessible blocks for the switch test.")
        selected = self.select(next_interface)
        if selected["selection_revision"] <= first_revision:
            raise RuntimeError("The selection revision failed to advance.")
        old_cursor = self.tool("list_blocks", {"page_size": 1, "cursor": old_page["next_cursor"]}, allow_error=True)
        if old_cursor.get("code") != "invalid_cursor":
            raise RuntimeError("A cursor from the previous ship remained usable.")
        new_blocks = self.tool("list_blocks", {"page_size": 5})["blocks"]
        if not new_blocks or any(block["selection_revision"] != selected["selection_revision"] for block in new_blocks):
            raise RuntimeError("Block reads did not follow the newly selected interface.")
        print("Switched interfaces in the same MCP session and invalidated the previous cursor.", flush=True)
        return selected["selection_revision"]

    def verify_lamp(self, lamp_id, enabled, revision):
        before = self.tool("get_block", {"block_id": lamp_id})
        if before.get("enabled") is not True and before.get("enabled") is not False:
            raise RuntimeError("The block does not report an enabled state.")
        if before["enabled"] == enabled:
            raise RuntimeError("Select a reviewed light whose current enabled state differs from the requested state.")
        outcome = self.tool("set_property", {
            "block_ids": [lamp_id], "property": "enabled", "value": enabled, "selection_revision": revision,
        })
        if outcome["status"] != "completed":
            raise RuntimeError(f"Light command ended with {outcome['status']}.")
        status = self.tool("get_command_status", {"command_id": outcome["command_id"]})
        if status["status"] != "completed":
            raise RuntimeError("The stored command status disagrees with the write response.")
        block = self.tool("get_block", {"block_id": lamp_id})
        if block.get("enabled") is not enabled:
            raise RuntimeError("The live light state disagrees with the command result.")
        print("The light change completed and live readback matched.", flush=True)

    def find_programmable_block(self):
        rows = self.tool("list_blocks", {"type": "MyProgrammableBlock", "page_size": 5})["blocks"]
        if not rows:
            raise RuntimeError("Build a programmable block on the selected grid for the script test.")
        return rows[0]["block_id"]

    def verify_controls(self, block_id, revision):
        controls = self.tool("get_block_controls", {"block_id": block_id})
        properties = {item["id"]: item for item in controls["properties"]}
        actions = {item["id"] for item in controls["actions"]}
        if "OnOff" not in properties or "OnOff_On" not in actions:
            raise RuntimeError("The block lacks the OnOff property or action.")
        before = properties["OnOff"]["value"]
        changed = self.tool("set_property", {
            "block_ids": [block_id], "property": "OnOff", "value": not before, "selection_revision": revision,
        })
        if changed["status"] != "completed" or changed["targets"][0]["value"] is before:
            raise RuntimeError(f"set_property ended with {changed['status']}.")
        restored = self.tool("apply_action", {
            "block_ids": [block_id], "action": "OnOff_On" if before else "OnOff_Off", "selection_revision": revision,
        })
        after = {item["id"]: item for item in self.tool("get_block_controls", {"block_id": block_id})["properties"]}
        if restored["status"] != "accepted" or after["OnOff"]["value"] != before:
            raise RuntimeError("apply_action did not restore the original OnOff state.")
        print(f"Read {len(properties)} properties and {len(actions)} actions; set and restored OnOff.", flush=True)

    def verify_program(self, block_id, revision):
        padding = "".join(f"// GridMCP live test padding line {line:04d} <&> keeps the upload in parts\n"
                          for line in range(260))
        code = (
            "public Program() { }\n"
            "public void Main(string argument, UpdateType updateSource)\n"
            "{\n"
            "    Echo(\"GridMCP echo: \" + argument);\n"
            "}\n" + padding
        )
        written = self.tool("write_program", {"block_id": block_id, "code": code, "selection_revision": revision})
        if written["status"] != "completed" or written["parts"] < 2 or written.get("compiled") is not True:
            raise RuntimeError(f"write_program ended with {written['status']} in {written.get('parts')} part(s).")
        stored = self.tool("read_program", {"block_id": block_id})
        if stored["code"] != code:
            raise RuntimeError("The game stored a different script than was sent.")
        if not stored["scripts_enabled"]:
            raise RuntimeError("Enable in-game scripts in the world settings to run the script test.")
        ran = self.tool("run_program", {"block_id": block_id, "argument": "live-test",
                                        "selection_revision": revision})
        if ran["status"] != "completed" or "GridMCP echo: live-test" not in ran["detailed_info"]:
            raise RuntimeError(f"run_program ended with {ran['status']}: {ran.get('detailed_info', '')[:200]}")
        broken = self.tool("write_program", {"block_id": block_id, "code": "public void Main() { nope }",
                                             "selection_revision": revision})
        print(f"Wrote a {len(code)}-character script in {written['parts']} parts, read it back unchanged, "
              f"ran it and received its Echo output.", flush=True)
        refused = self.tool("run_program", {"block_id": block_id, "selection_revision": revision})
        if broken.get("compiled") is not False or refused["status"] != "rejected":
            raise RuntimeError("A broken script was not reported as a compile failure.")
        print("A broken script reported compiled=false and its run was refused: "
              + " ".join(refused["detailed_info"].split())[:100], flush=True)
        self.tool("write_program", {"block_id": block_id, "code": code, "selection_revision": revision})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--catalog", action="store_true", help="list authorized interfaces, then exit")
    target.add_argument("--interface", help="interface ID of the explicitly selected test ship")
    parser.add_argument("--reads", type=int, default=5)
    parser.add_argument("--switch-to", help="second interface ID to verify an in-session switch")
    parser.add_argument("--lamp", help="explicit block ID of a reviewed test light")
    parser.add_argument("--value", choices=("on", "off"))
    parser.add_argument("--controls", help="block ID for a terminal property and action test")
    parser.add_argument("--program", nargs="?", const="auto",
                        help="programmable block ID for a script test (default: the first one found)")
    args = parser.parse_args()
    if not 1 <= args.reads <= 1000 or bool(args.lamp) != bool(args.value):
        parser.error("Use 1 through 1,000 reads and supply --lamp and --value together.")
    if args.catalog and (args.switch_to or args.lamp or args.controls or args.program):
        parser.error("Select an initial interface before testing a switch or a lamp.")
    if args.switch_to and args.switch_to == args.interface:
        parser.error("Use different interface IDs for the switch test.")
    command = [sys.executable, "-B", str(ROOT / "server" / "serve.py"), "--config", str(args.config)]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8") as process:
        try:
            probe = LiveProbe(process)
            probe.initialize()
            if args.catalog:
                print(json.dumps(probe.available(), indent=2, ensure_ascii=False))
                return
            probe.select(args.interface)
            revision = probe.verify_reads(args.reads)
            if args.switch_to:
                revision = probe.verify_switch(args.switch_to, revision)
            if args.lamp:
                probe.verify_lamp(args.lamp, args.value == "on", revision)
            if args.controls:
                probe.verify_controls(args.controls, revision)
            if args.program:
                program = probe.find_programmable_block() if args.program == "auto" else args.program
                probe.verify_program(program, revision)
        finally:
            process.stdin.close()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, BrokenPipeError, queue.Empty) as error:
        raise SystemExit(str(error) or "The MCP process did not answer before the test deadline.")

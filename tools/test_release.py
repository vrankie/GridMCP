"""Live release acceptance test for GridMCP in an offline world (see docs/lokale-test.md, "Release acceptance").

    python -B tools/test_release.py --config <local-config.json> --interface <interface-id> [--switch-to <id>]

Talks to the adapter through MCP stdio, like a real client. It finds test blocks on the selected ship by exact
name, runs every case it has blocks for, restores what it changed and prints PASS, FAIL or SKIP per case. It
exits with 1 if any case fails. No case needs a programmable block; "GridMCP Test" only adds the empty-script case.

    GridMCP Light        an interior light or spotlight
    GridMCP Assembler    an assembler in assembly mode (any type, also modded); its queue is left as found
    GridMCP Air Vent     (optional) an air vent
    GridMCP Test         (optional) a programmable block whose script may be cleared and restored

--switch-to names a second enabled interface; the cell-reference case selects it and comes back.
--auto (test worlds only) uses the first block of each type when no block has the test name.
"""

import argparse
import json
import queue
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from test_live import LiveProbe  # noqa: E402

NAMES = ("Light", "Assembler", "Air Vent", "Test")
# Block types --auto falls back to, in order of preference.
AUTO_TYPES = {"Light": ("InteriorLight", "ReflectorLight"), "Assembler": ("MyObjectBuilder_Assembler/",),
              "Air Vent": ("AirVent",), "Test": ("MyProgrammableBlock",)}
# The only components queue_components accepted before v0.3.0.
OLD_RECIPES = {"SteelPlate", "Construction", "Girder", "MetalGrid", "InteriorPlate", "SmallTube", "LargeTube",
               "Motor", "Display", "BulletproofGlass", "Computer"}


def start_adapter(config):
    command = [sys.executable, "-B", str(ROOT.parent / "server" / "serve.py"), "--config", str(config)]
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8")
    probe = LiveProbe(process)
    probe.initialize()
    return process, probe


def stop_adapter(process):
    process.stdin.close()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


class Release:
    def __init__(self, probe):
        self.probe = probe
        self.results = []

    def tool(self, name, arguments=None):
        return self.probe.tool(name, arguments, allow_error=True)

    def revision(self):
        return self.probe.ready()["selection_revision"]

    def record(self, case, ok, detail):
        verdict = "PASS" if ok else "FAIL"
        self.results.append((case, verdict, detail))
        print(f"{verdict}  {case}: {detail}", flush=True)

    def skip(self, case, reason):
        self.results.append((case, "SKIP", reason))
        print(f"SKIP  {case}: {reason}", flush=True)

    def find(self, auto=False):
        found = {}
        for short in NAMES:
            name = f"GridMCP {short}"
            rows = self.tool("list_blocks", {"name": name, "page_size": 20}).get("blocks", [])
            exact = [row for row in rows if row.get("name") == name]
            if len(exact) > 1:
                raise RuntimeError(f"More than one block is named '{name}'.")
            if exact:
                found[short] = exact[0]["block_id"]
            elif auto:
                for kind in AUTO_TYPES[short]:
                    rows = self.tool("list_blocks", {"type": kind, "page_size": 20}).get("blocks", [])
                    rows = [row for row in rows if row.get("functional")]
                    if rows:
                        found[short] = rows[0]["block_id"]
                        print(f"INFO  using '{rows[0].get('name')}' as GridMCP {short}", flush=True)
                        break
        return found

    @staticmethod
    def control(controls, identifier):
        return next((row for row in controls.get("properties", []) if row["id"] == identifier), None)

    # ---- 9: falloff, 4: ranges, 5: parameterized actions, 3: custom data -----------------------------

    def light(self, light):
        controls = self.tool("get_block_controls", {"block_id": light})
        block = self.tool("get_block", {"block_id": light})
        falloff = self.control(controls, "Falloff")
        if falloff is None or "light" not in block:
            self.skip("light falloff matches the terminal", "the light has no Falloff slider")
        else:
            self.record("light falloff matches the terminal", abs(block["light"]["falloff"] - falloff["value"]) < 1e-4,
                        f"get_block {block['light']['falloff']}, terminal {falloff['value']}")

        radius = self.control(controls, "Radius")
        ranged = radius is not None and all(key in radius for key in ("minimum", "maximum", "default", "step"))
        self.record("number properties report minimum, maximum, default and step", ranged,
                    json.dumps({key: radius.get(key) for key in ("minimum", "maximum", "default", "step")})
                    if radius else "no Radius property")
        integers = [row for row in controls.get("properties", []) if row["type"] == "Int64"]
        if integers:
            self.record("Int64 properties report options or a range",
                        all("step" in row and ("options" in row or "maximum" in row) for row in integers),
                        ", ".join(row["id"] for row in integers))

        actions = {row["id"]: row for row in controls.get("actions", [])}
        if "SetRadius" not in actions or not radius:
            self.skip("SetRadius applies its parameter", "the light has no SetRadius action")
        else:
            self.record("SetRadius is marked as needing a value", actions["SetRadius"].get("parameters") == 1,
                        f"parameters {actions['SetRadius'].get('parameters')}")
            refused = self.tool("apply_action", {"block_ids": [light], "action": "SetRadius",
                                                 "selection_revision": self.revision()})
            self.record("SetRadius without a value is refused, not reported as applied",
                        refused.get("code") == "parameter_required", f"answer {refused.get('code') or refused.get('status')}")
            original = radius["value"]
            target = round((radius["minimum"] + radius["maximum"]) / 2, 1)
            if abs(target - original) < 0.5:
                target = round(radius["minimum"] + (radius["maximum"] - radius["minimum"]) / 4, 1)
            applied = self.tool("apply_action", {"block_ids": [light], "action": "SetRadius", "parameters": [target],
                                                 "selection_revision": self.revision()})
            after = self.control(self.tool("get_block_controls", {"block_id": light}), "Radius")["value"]
            self.record("SetRadius applies its parameter", applied.get("status") == "accepted" and abs(after - target) < 0.01,
                        f"status {applied.get('status')}, radius {original} -> {after} (asked {target})")
            restored = self.tool("set_property", {"block_ids": [light], "property": "Radius", "value": original,
                                                  "selection_revision": self.revision()})
            if restored.get("status") != "completed":
                print(f"WARN  could not restore the radius {original}; set it by hand", flush=True)

        saved = self.tool("read_custom_data", {"block_id": light})
        if "custom_data" not in saved:
            self.record("custom data of a non-programmable block is readable", False, saved.get("code", "no data"))
            return
        marker = "[GridMCP release test]\nvalue=1\n"
        self.tool("write_custom_data", {"block_id": light, "text": marker, "selection_revision": self.revision()})
        read = self.tool("read_custom_data", {"block_id": light}).get("custom_data")
        self.tool("write_custom_data", {"block_id": light, "text": saved["custom_data"],
                                        "selection_revision": self.revision()})
        back = self.tool("read_custom_data", {"block_id": light}).get("custom_data")
        self.record("custom data of a non-programmable block is readable", read == marker and back == saved["custom_data"],
                    f"wrote and read {len(marker)} characters, restored {len(saved['custom_data'])}")

    # ---- 2: recipes, any assembler, queue removal ------------------------------------------------------

    def assembler(self, assembler):
        before = self.tool("get_production_queue", {"assembler_id": assembler})
        if before.get("mode") != "Assembly":
            self.skip("queue a recipe outside the old list", f"assembler mode {before.get('mode', before.get('code'))}")
            return
        recipes, cursor = [], None
        while True:
            page = self.tool("list_recipes", {"assembler_id": assembler, **({"cursor": cursor} if cursor else {})})
            recipes += page.get("recipes", [])
            cursor = page.get("next_cursor")
            if not cursor:
                break
        self.record("list_recipes lists the assembler's blueprints", len(recipes) > 0, f"{len(recipes)} blueprints")
        kits = self.tool("list_recipes", {"assembler_id": assembler, "include_blocks": True, "page_size": 1})
        self.record("block kits only with include_blocks",
                    all(row.get("kind") == "item" for row in recipes) and kits.get("total", 0) >= len(recipes),
                    f"{len(recipes)} item recipes, {kits.get('total')} with block kits")
        extra = next((row for row in recipes if row.get("item") and row["item"] not in OLD_RECIPES), None)
        if extra is None:
            self.skip("queue a recipe outside the old list", "the assembler only makes the old components")
            return
        queued = self.tool("queue_components", {"assembler_id": assembler, "component": extra["blueprint"],
                                                "quantity": 1, "selection_revision": self.revision()})
        self.record("queue a recipe outside the old list", queued.get("status") == "accepted" and "queue_id" in queued,
                    f"{extra['blueprint']}: {queued.get('status', queued.get('code'))}")
        if "queue_id" not in queued:
            return
        removed = self.tool("remove_queue_items", {"assembler_id": assembler, "queue_id": queued["queue_id"],
                                                   "run_count": 1, "selection_revision": self.revision()})
        after = self.tool("get_production_queue", {"assembler_id": assembler})
        same = [row["queue_id"] for row in after.get("queue", [])] == [row["queue_id"] for row in before.get("queue", [])]
        self.record("remove_queue_items removes the queued line", removed.get("status") == "completed" and same,
                    f"status {removed.get('status', removed.get('code'))}, queue restored {same}")

    # ---- 9: air vent ---------------------------------------------------------------------------------

    def air_vent(self, vent):
        data = self.tool("get_block", {"block_id": vent}).get("air_vent", {})
        level = data.get("oxygen_level")
        self.record("air vent reports oxygen level and status",
                    isinstance(level, (int, float)) and 0 <= level <= 1 and isinstance(data.get("status"), str),
                    json.dumps(data))

    # ---- 8: empty script -----------------------------------------------------------------------------

    def empty_script(self, program):
        saved = self.tool("read_program", {"block_id": program})
        cleared = self.tool("write_program", {"block_id": program, "code": "", "selection_revision": self.revision()})
        restored = self.tool("write_program", {"block_id": program, "code": saved.get("code", ""),
                                               "selection_revision": self.revision()})
        self.record("an empty script is reported as cleared",
                    cleared.get("cleared") is True and cleared.get("compiled") is False,
                    f"cleared {cleared.get('cleared')}, compiled {cleared.get('compiled')}; "
                    f"restored {len(saved.get('code', ''))} characters ({restored.get('status')})")

    # ---- 7: cell references --------------------------------------------------------------------------

    def cell_reference(self, interface, switch_to):
        rows, cursor = [], None
        for _ in range(20):
            page = self.tool("list_blocks", {"page_size": 100, **({"cursor": cursor} if cursor else {})})
            rows = [row for row in page.get("blocks", []) if row.get("reference") == "cell"]
            cursor = page.get("next_cursor")
            if rows or not cursor:
                break
        if not rows:
            self.skip("cell references survive a reselection", "no armour or other cube-only block found")
            return
        cell = rows[0]["block_id"]
        if not switch_to:
            self.skip("cell references survive a reselection", "pass --switch-to with a second interface")
            return
        self.probe.select(switch_to)
        self.probe.select(interface)
        again = self.tool("get_block", {"block_id": cell})
        self.record("cell references survive a reselection", again.get("block_id") == cell,
                    f"{cell}: {again.get('code', 'readable')}")

    # ---- 6: selection across adapters ----------------------------------------------------------------

    def handover(self, config, interface):
        process, second = start_adapter(config)
        try:
            status = second.tool("get_ship_status", allow_error=True)
            self.record("a new MCP session continues with the selected ship",
                        status.get("status") == "online" and status.get("interface_id") == interface,
                        f"status {status.get('status', status.get('code'))}, interface {status.get('interface_id')}")
        finally:
            stop_adapter(process)
        back = self.tool("get_ship_status")
        self.record("the earlier session keeps its selection", back.get("interface_id") == interface,
                    f"status {back.get('status', back.get('code'))}, interface {back.get('interface_id')}")

    def no_programmable_block(self):
        page = self.tool("list_blocks", {"type": "MyProgrammableBlock", "page_size": 1})
        print(f"INFO  programmable blocks on the selection: {'yes' if page.get('blocks') else 'none'}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--interface", required=True, help="interface ID of the test ship")
    parser.add_argument("--switch-to", help="a second enabled interface, for the cell reference case")
    parser.add_argument("--report", type=Path, help="also write the results as JSON")
    parser.add_argument("--auto", action="store_true", help="test worlds only: pick unnamed blocks by type")
    args = parser.parse_args()

    process, probe = start_adapter(args.config)
    test = Release(probe)
    try:
        status = probe.select(args.interface)
        if status.get("mod_version", "0") < "0.3.0":
            raise RuntimeError("The game runs a GridMCP mod older than 0.3.0. Install the new build first.")
        print(f"Adapter {status.get('adapter_version')}, mod {status.get('mod_version')}", flush=True)
        test.no_programmable_block()
        blocks = test.find(args.auto)
        if "Light" in blocks:
            test.light(blocks["Light"])
        else:
            test.skip("light cases", "no 'GridMCP Light'")
        if "Assembler" in blocks:
            test.assembler(blocks["Assembler"])
        else:
            test.skip("production cases", "no 'GridMCP Assembler'")
        if "Air Vent" in blocks:
            test.air_vent(blocks["Air Vent"])
        else:
            test.skip("air vent reports oxygen level and status", "no 'GridMCP Air Vent'")
        if "Test" in blocks:
            test.empty_script(blocks["Test"])
        else:
            test.skip("an empty script is reported as cleared", "no 'GridMCP Test' programmable block")
        test.cell_reference(args.interface, args.switch_to)
        test.handover(args.config, args.interface)
    finally:
        stop_adapter(process)

    failed = [case for case, verdict, _ in test.results if verdict == "FAIL"]
    print(f"\n{len(test.results) - len(failed)} of {len(test.results)} cases passed or skipped; {len(failed)} failed.")
    if args.report:
        args.report.write_text(json.dumps([dict(zip(("case", "verdict", "detail"), row)) for row in test.results],
                                          indent=2, ensure_ascii=False), encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, BrokenPipeError, queue.Empty) as error:
        raise SystemExit(str(error) or "The MCP process did not answer before the test deadline.")

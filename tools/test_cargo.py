"""Repeatable Survival validation of cargo transfers in a prepared test world (docs/lokale-test.md, "Cargo validation").

    python -B tools/test_cargo.py --config <local-config.json> --interface <interface-id> [--report cargo.json]

Needs GridMCP mod 0.3.0 or later. The script uses the same tool path as an MCP client, finds containers on the
selected ship by their exact names, runs every case it has blocks for, restores what it moved and prints PASS,
FAIL or SKIP per case. It exits with 1 if any case fails. Run it powered and again without power.
In a test world, --auto uses two unnamed cargo containers when A and B are not named: A is one holding a stack of at
least 2, B another one the game reports a conveyor route to.

    GridMCP Cargo A         conveyor-connected source with at least 2 items or kg of one stack
    GridMCP Cargo B         conveyor-connected destination with free space
    GridMCP Cargo Isolated  container with no conveyor connection to A
    GridMCP Cargo Docked    (optional) container on a ship docked to this one through a connector
    GridMCP Cargo Small     (optional) container reached from A only through small conveyors or ports;
                            put a Large Steel Tube stack in A for this case
    GridMCP Cargo Full      (optional) conveyor-connected container with room for less than A's stack
"""

import json

import argparse
import sys
import time
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))

from ship_bridge import Bridge, BridgeError, Configuration  # noqa: E402

NAMES = ("A", "B", "Isolated", "Docked", "Small", "Full")


class CargoProbe:
    def __init__(self, bridge):
        self.bridge = bridge
        self.results = []

    def call(self, action, arguments):
        return self.bridge.call(action, self.bridge.tools[action].validate(arguments))

    def wait(self, predicate, what, seconds=15):
        deadline = time.monotonic() + seconds
        last = None
        while time.monotonic() < deadline:
            try:
                value = predicate()
                if value:
                    return value
            except BridgeError as error:
                last = error.payload.get("code")
            time.sleep(0.25)
        raise SystemExit(f"Timed out waiting for {what} ({last}).")

    def select(self, interface_id):
        catalog = self.wait(lambda: self.call("list_ships", {}), "the game catalog")
        if not any(ship["interface_id"] == interface_id for ship in catalog["ships"]):
            raise SystemExit("The interface is not in the catalog. Switch it On in the game.")
        self.call("select_ship", {"interface_id": interface_id, "selection_revision": catalog["selection_revision"]})
        status = self.wait(lambda: (lambda s: s if s.get("interface_id") == interface_id and s.get("coverage") == "ready"
                                    else None)(self.call("get_ship_status", {})), "the selected ship")
        if status.get("mod_version", "0") < "0.3.0":
            raise SystemExit("The game runs a GridMCP mod older than 0.3.0, which keeps cargo transfers off.")
        print(f"Adapter {status.get('adapter_version')}, mod {status.get('mod_version')}", flush=True)
        return status

    def revision(self):
        return self.call("get_ship_status", {})["selection_revision"]

    def containers(self):
        found = {}
        for short in NAMES:
            name = f"GridMCP Cargo {short}"
            rows = self.call("list_blocks", {"name": name, "page_size": 10})["blocks"]
            exact = [row for row in rows if row.get("name") == name]
            if len(exact) > 1:
                raise SystemExit(f"More than one block is named '{name}'.")
            if exact:
                found[short] = exact[0]["block_id"]
        return found

    def auto_pair(self):
        """Pick a source with a stack of at least 2 and a second cargo container (test worlds only)."""
        rows = self.call("list_blocks", {"type": "CargoContainer", "page_size": 100})["blocks"]
        rows = [row for row in rows if row.get("functional") and row.get("inventory_count")]
        for source in rows:
            if any(Decimal(s["amount"]) >= 2 for s in self.stacks(source["block_id"])):
                others = [row for row in rows if row["block_id"] != source["block_id"]]
                if others:
                    print(f"INFO  using '{source.get('name')}' as A and '{others[0].get('name')}' as B", flush=True)
                    return {"A": source["block_id"], "B": others[0]["block_id"]}
        return {}

    def unpowered(self, a, b, isolated, stack):
        """Without power the conveyor system carries nothing: each transfer is refused and nothing moves."""
        before = (self.total(a, stack["item_type"]), self.total(b, stack["item_type"]))
        too_much = Decimal(stack["amount"]) + 1
        wrong_unit = "kg" if stack["unit"] == "items" else "items"
        cases = [
            ("exact transfer A -> B without power", "conveyor_unavailable", lambda: self.transfer(a, b, stack, 1)),
            ("exact amount above the stack without power", "conveyor_unavailable",
             lambda: self.transfer(a, b, stack, too_much)),
            ("up_to above the stack without power", "conveyor_unavailable",
             lambda: self.transfer(a, b, stack, too_much, up_to=True)),
            ("amount in the wrong unit without power", "invalid_amount",
             lambda: self.transfer(a, b, stack, 1, unit=wrong_unit)),
        ]
        if isolated:
            cases.append(("no conveyor route without power", "conveyor_unavailable",
                          lambda: self.transfer(a, isolated, stack, 1)))
        for case, code, action in cases:
            self.expect_refusal(case, code, action)
        after = (self.total(a, stack["item_type"]), self.total(b, stack["item_type"]))
        self.record("nothing moved without power", before == after, f"A and B before {before}, after {after}")

    def finish(self, report):
        failed = [case for case, verdict, _ in self.results if verdict == "FAIL"]
        print(f"\n{len(self.results) - len(failed)} of {len(self.results)} cases passed or skipped; "
              f"{len(failed)} failed.", flush=True)
        if report:
            report.write_text(json.dumps([dict(zip(("case", "verdict", "detail"), row)) for row in self.results],
                                         indent=2, ensure_ascii=False), encoding="utf-8")
        return 1 if failed else 0

    def stacks(self, block_id):
        return self.call("list_inventory", {"block_id": block_id, "page_size": 100})["items"]

    def total(self, block_id, item_type):
        return sum((Decimal(item["amount"]) for item in self.stacks(block_id) if item["item_type"] == item_type),
                   Decimal(0))

    def transfer(self, source, destination, stack, amount, unit=None, up_to=False):
        return self.call("transfer_items", {
            "source_block_id": source, "destination_block_id": destination, "item_type": stack["item_type"],
            "stack_id": stack["stack_id"], "amount": str(amount), "unit": unit or stack["unit"],
            "up_to": up_to, "selection_revision": self.revision(),
        })

    def record(self, case, ok, detail):
        self.results.append((case, "PASS" if ok else "FAIL", detail))
        print(f"{'PASS' if ok else 'FAIL'}  {case}: {detail}", flush=True)

    def skip(self, case, reason):
        self.results.append((case, "SKIP", reason))
        print(f"SKIP  {case}: {reason}", flush=True)

    def expect_refusal(self, case, code, action):
        try:
            outcome = action()
        except BridgeError as error:
            got = error.payload.get("code")
            self.record(case, got == code, f"refused with {got} (expected {code})")
            return
        moved = outcome.get("observed_moved")
        self.record(case, outcome.get("status") == "rejected" and outcome.get("reason") == code,
                    f"status {outcome.get('status')}, moved {moved} (expected refusal {code})")

    def moved_exactly(self, case, source, destination, stack, amount):
        before_source = self.total(source, stack["item_type"])
        before_destination = self.total(destination, stack["item_type"])
        try:
            outcome = self.transfer(source, destination, stack, amount)
        except BridgeError as error:
            self.record(case, False, f"refused with {error.payload.get('code')}: {error.payload.get('message')}")
            return False
        after_source = self.total(source, stack["item_type"])
        after_destination = self.total(destination, stack["item_type"])
        ok = (outcome["status"] == "completed" and before_source - after_source == amount
              and after_destination - before_destination == amount)
        self.record(case, ok, f"status {outcome['status']}, source -{before_source - after_source}, "
                              f"destination +{after_destination - before_destination}, requested {amount}")
        return ok

    def move_back(self, source, destination, item_type, amount):
        """Return `amount` of item_type from destination to source, whatever stacks it landed in."""
        remaining = Decimal(amount)
        for stack in self.stacks(destination):
            if remaining <= 0:
                break
            if stack["item_type"] != item_type:
                continue
            part = min(remaining, Decimal(stack["amount"]))
            self.transfer(destination, source, stack, part)
            remaining -= part
        if remaining > 0:
            print(f"WARN  could not restore {remaining} {item_type}; move it back by hand", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--interface", required=True, help="interface ID of the test ship")
    parser.add_argument("--report", type=Path, help="also write the results as JSON")
    parser.add_argument("--auto", action="store_true", help="test worlds only: pick unnamed containers")
    parser.add_argument("--unpowered", action="store_true",
                        help="the grid has no power: every transfer must be refused and nothing may move")
    args = parser.parse_args()

    bridge = Bridge(Configuration.read(args.config))
    probe = CargoProbe(bridge)
    try:
        probe.select(args.interface)
        blocks = probe.containers()
        missing = [name for name in ("A", "B") if name not in blocks]
        if missing and args.auto:
            blocks.update(probe.auto_pair())
            missing = [name for name in ("A", "B") if name not in blocks]
        if missing:
            raise SystemExit("Name the containers 'GridMCP Cargo A' and 'GridMCP Cargo B' on the selected ship.")
        a, b = blocks["A"], blocks["B"]
        stacks = probe.stacks(a)
        stack = next((s for s in stacks if Decimal(s["amount"]) >= 2), None)
        if stack is None:
            raise SystemExit("Put at least 2 items or 2 kg of one stack in 'GridMCP Cargo A'.")
        unit_amount = Decimal(1)
        print(f"Using stack {stack['stack_id']}: {stack['amount']} {stack['unit']} of {stack['item_type']}", flush=True)
        if args.unpowered:
            probe.unpowered(a, b, blocks.get("Isolated"), stack)
            return probe.finish(args.report)

        if probe.moved_exactly("exact transfer A -> B", a, b, stack, unit_amount):
            probe.move_back(a, b, stack["item_type"], unit_amount)

        stack = next(s for s in probe.stacks(a) if s["item_type"] == stack["item_type"])
        too_much = Decimal(stack["amount"]) + 1
        probe.expect_refusal("exact amount above the stack", "insufficient_stock",
                             lambda: probe.transfer(a, b, stack, too_much))

        before = probe.total(b, stack["item_type"])
        try:
            outcome = probe.transfer(a, b, stack, too_much, up_to=True)
            status = outcome["status"]
        except BridgeError as error:
            status = "refused: " + str(error.payload.get("code"))
        moved = probe.total(b, stack["item_type"]) - before
        probe.record("up_to above the stack", status in ("completed", "partial") and
                     0 < moved <= Decimal(stack["amount"]),
                     f"status {status}, moved {moved} of at most {stack['amount']}")
        if moved > 0:
            probe.move_back(a, b, stack["item_type"], moved)

        wrong_unit = "kg" if stack["unit"] == "items" else "items"
        stack = next(s for s in probe.stacks(a) if s["item_type"] == stack["item_type"])
        probe.expect_refusal("amount in the wrong unit", "invalid_amount",
                             lambda: probe.transfer(a, b, stack, unit_amount, unit=wrong_unit))

        if "Isolated" in blocks:
            probe.expect_refusal("no conveyor route", "conveyor_unavailable",
                                 lambda: probe.transfer(a, blocks["Isolated"], stack, unit_amount))
        else:
            probe.skip("no conveyor route", "no 'GridMCP Cargo Isolated'")

        if "Docked" in blocks:
            if probe.moved_exactly("to a connector-docked ship", a, blocks["Docked"], stack, unit_amount):
                probe.move_back(a, blocks["Docked"], stack["item_type"], unit_amount)
        else:
            probe.skip("to a connector-docked ship", "no 'GridMCP Cargo Docked' in the selection")

        tube = next((s for s in probe.stacks(a) if s["item_type"].endswith("/LargeTube")), None)
        if "Small" in blocks and tube is not None:
            probe.expect_refusal("large item through small conveyors", "conveyor_unavailable",
                                 lambda: probe.transfer(a, blocks["Small"], tube, Decimal(1)))
        else:
            probe.skip("large item through small conveyors", "needs 'GridMCP Cargo Small' and a LargeTube stack in A")

        if "Full" in blocks:
            stack = next(s for s in probe.stacks(a) if s["item_type"] == stack["item_type"])
            before = probe.total(blocks["Full"], stack["item_type"])
            try:
                outcome = probe.transfer(a, blocks["Full"], stack, Decimal(stack["amount"]), up_to=True)
                status = outcome["status"]
            except BridgeError as error:
                status = "refused: " + str(error.payload.get("code"))
            moved = probe.total(blocks["Full"], stack["item_type"]) - before
            probe.record("up_to into a nearly full container", status in ("completed", "partial", "refused: insufficient_capacity")
                         and 0 <= moved < Decimal(stack["amount"]), f"status {status}, moved {moved} of {stack['amount']}")
            if moved > 0:
                probe.move_back(a, blocks["Full"], stack["item_type"], moved)
        else:
            probe.skip("up_to into a nearly full container", "no 'GridMCP Cargo Full'")
    finally:
        bridge.close()

    return probe.finish(args.report)

if __name__ == "__main__":
    raise SystemExit(main())

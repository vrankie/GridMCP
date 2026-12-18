"""Survival validation of cargo transfers in a prepared test world (see docs/lokale-test.md, "Cargo validation").

    python -B tools/test_cargo.py --config <local-config.json> --interface <interface-id>

Needs the test mod installed with `tools/Install-LocalTestMod.ps1 -EnableCargo`; the Workshop build keeps cargo
transfers off. The script finds containers on the selected ship by their exact names, runs every case it has
blocks for, restores what it moved and prints PASS, FAIL or SKIP per case. It exits with 1 if any case fails.

    GridMCP Cargo A         conveyor-connected source with at least 2 items or kg of one stack
    GridMCP Cargo B         conveyor-connected destination with free space
    GridMCP Cargo Isolated  container with no conveyor connection to A
    GridMCP Cargo Docked    (optional) container on a ship docked to this one through a connector
    GridMCP Cargo Small     (optional) container reached from A only through small conveyors or ports;
                            put a Large Steel Tube stack in A for this case
"""

import argparse
import sys
import time
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))

from ship_bridge import Bridge, BridgeError, Configuration  # noqa: E402

NAMES = ("A", "B", "Isolated", "Docked", "Small")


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
        if not status.get("cargo_transfers_validated"):
            raise SystemExit("Cargo transfers are off in this build. Install the test mod with -EnableCargo.")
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
    args = parser.parse_args()

    bridge = Bridge(Configuration.read(args.config), experimental=True)
    probe = CargoProbe(bridge)
    try:
        probe.select(args.interface)
        blocks = probe.containers()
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
    finally:
        bridge.close()

    failed = [case for case, verdict, _ in probe.results if verdict == "FAIL"]
    print(f"\n{len(probe.results) - len(failed)} of {len(probe.results)} cases passed or skipped; "
          f"{len(failed)} failed.", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

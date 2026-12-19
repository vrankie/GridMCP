# Local test and acceptance checklist

The mod target is Space Engineers 1 on Windows, game build 1.211.019. Use a separate offline world with only this mod during the first run. The small and large Ship Companion Interface blocks use the mod's own models in `mod/Models`. Each is an airtight full cube that mounts on every face; aim at the screen in the front bay and press K to open its control panel. They use the native On/Off switch and normal saved enabled state.

## Load locally

From the development checkout, compile the C# source and validate the definitions with the commands in the [developer documentation](ontwikkeling.md#run-automated-checks). Copy the `mod/Data`, `mod/Models` and `mod/Textures` directories into a new local mod folder. Keep the compilation folder `Data/Scripts/SEShipMcp` intact.

```powershell
$modTarget = Join-Path $env:APPDATA 'SpaceEngineers/Mods/SEShipMcpDev'
if (Test-Path -LiteralPath $modTarget) { throw 'Choose an unused local mod folder.' }
New-Item -ItemType Directory -Path $modTarget
Copy-Item -LiteralPath './mod/Data', './mod/Models', './mod/Textures' -Destination $modTarget -Recurse
```

To update an existing local copy, close the game and run `./tools/Install-LocalTestMod.ps1` from your own PowerShell. It replaces `Data`, `Models` and `Textures` in `%APPDATA%/SpaceEngineers/Mods/SEShipMcpDev` and lists the installed definitions, models and icons.

In the game, create a separate offline Creative world and enable **SEShipMcpDev** in its mod list. After loading, find **Ship Companion Interface** in the G menu and place it on a grid. Its terminal uses the native functional-block controls. Look for the companion's transport v3 startup marker in the newest `%APPDATA%/SpaceEngineers/SpaceEngineers_*.log`. The in-game load checks the runtime compiler and whitelist.

Keep the interface **On** on each ship or station the companion should use. Find the game-managed folder containing the companion's `state-a.xml` or `state-b.xml`. For the local test mod above, this is `%APPDATA%/SpaceEngineers/Storage/SEShipMcpDev_SEShipMcp`. Use that directory as `storage_path` in the [adapter configuration](../server/README.md). The same configuration works after reopening the world or switching between enabled ships. Use one adapter process at a time.

With the game running, use `python -B tools/test_live.py --config <local-config.json> --catalog` to show enabled interface IDs. Use `--interface <interface-id> --reads 1000` in place of `--catalog` to measure real request and acknowledgement exchanges. Add `--switch-to <second-interface-id>` to verify a second interface in the same connection. In the test world, add `--lamp <block-id> --value off` to switch an enabled test light off and verify the live result.

Use **Off** to remove an interface from the catalog. To remove the development setup, stop the adapter and remove the test mod from the test world's mod list. Remove the local mod copy and the adapter entry from the control project when finished.

The mod no longer defines the original companion light blocks. In earlier test worlds, the game removes those blocks when the world loads. Place a new **Ship Companion Interface** from the G menu to connect the ship through transport v3. Upgrade the game mod and adapter together. Replace any old adapter configuration with one that contains `storage_path`.

## Test cases

| Area | Steps and expected observations |
| --- | --- |
| Startup and isolation | Verify the new model and native On/Off terminal. Check placement, paste and world reload. With the adapter stopped, verify the local block survey. A multiplayer or dedicated world must keep the companion offline. |
| Multiple interfaces on one grid | Build two interfaces on one grid and turn both On. Confirm that the catalog lists the grid once, through the lower interface ID. Turn that interface Off and confirm that the grid remains, now through the other ID, and that the old ID returns `interface_unavailable`. Select one, turn it Off and confirm that the selection clears while the grid stays in the catalog. Turn both Off and confirm that the grid disappears. |
| Connection and rights | Start with two enabled interfaces on separate grids and a third Off. Confirm that the adapter discovers only the enabled grids, starts without a selection and can switch between them. Attempt a stale selection revision and turn the current interface Off before a new read or write. Switch worlds and let contact lapse while paused. |
| Block scope | Count armor, multi-cell blocks, unfinished equipment, damaged blocks and inaccessible equipment independently. Compare the count and filters. Page through a list, add or rebuild a block and confirm that the old cursor or old cell reference expires. |
| Topology | Attach a rotor, hinge and piston and confirm accessible mechanical subgrids are included. Dock a separate grid with a connector and confirm that its accessible blocks are included; a grid held only by landing gear stays outside. Check that membership changes invalidate the old selection revision and requests. Previously: dock a separate grid with a connector or landing gear and verify that it stays outside the mechanical scope. Check merge, split and pasted-copy behavior. |
| Terminal control | Read `get_block_controls` for a light, a door and a thruster and compare with the terminal. Set a Boolean, a Single (with clamping at the range limit), a Color and a StringBuilder property and compare the read-back value. Apply actions such as `OnOff_Off` and `Open`. Turn the companion interface Off, repeat a request, and verify that it is refused and the block keeps its last state. |
| Scripts | Write a script that echoes its argument with `write_program`, run it with `run_program` and compare `detailed_info` with the terminal. Write a script with a compile error and check that `compiled` is false and that a run is refused. Write a script over 12 KB to exercise the upload in parts, set custom data, and repeat with in-game scripts disabled in the world settings. |
| Production | In Survival, queue a component and a recipe outside the eleven of v0.2 (for example a superconductor, ammunition or a modded item) on a basic, normal, industrial and modded assembler and a survival kit. Compare the request, accepted queue and actual delivery. Remove one line by `queue_id`, part of a line with `run_count`, and clear a test queue. Repeat with no materials, no power, cooperative and repeat mode, disassembly mode (refused) and a shared conveyor network. |
| Cargo | Run `tools/test_cargo.py` powered and without power, then the manual cases in [Cargo validation](#cargo-validation). |
| Release acceptance | Run `tools/test_release.py` on a grid with a programmable block and on a grid without one. |
| Transport and scale | Measure 1,000 successful live reads, including median and p95. Test interrupted writes, stale contacts, world pauses, version mismatch and duplicate IDs. Compare simulation speed and query latency on the same 1,000- and 10,000-block worlds with and without the mod. |

Record the game version, active mods, world settings, scenario, expected and actual results, timing and relevant error records. Keep personal ship names out of test reports.

## Initial coverage

| Definitions or ModAPI interfaces | Inspection | Available writes |
| --- | --- | --- |
| Real slim blocks, including armor | Definition, grid cell and orientation, build progress, integrity and damage | — |
| Accessible terminal and functional blocks | Name, group membership, inventory measurements, enabled, functional and working, custom data | Custom data |
| Every accessible terminal block | All terminal properties with range, step, default or options, and all actions with their parameter count, with `get_block_controls` | Any Boolean, Single, Int64, Color or StringBuilder property; any terminal action, with typed parameters where it needs them |
| Programmable blocks | Script, custom data, running state and detailed info | Write, compile and clear scripts, set custom data, run with an argument |
| Battery, gas tank, air vent or light | Battery charge in MWh, input and output in MW, tank capacity and contents in L, room oxygen level and vent status, light radius, intensity and falloff as in the terminal | — |
| Accessible ship controller on the anchor grid | Velocity, gravity and physical mass with world-frame vectors | — |
| Every assembler type, also modded, and survival kits | Mode, queue with `queue_id`, cooperative and repeat mode, progress, activity and usable blueprints | Append any blueprint the game lets it use; remove queue lines or clear the queue |
| Accessible inventories | Stack IDs, item definitions, exact quantities and units | Exact or "up to" transfers along a conveyor route the game reports |

An unrecognized block retains the inspection fields supported by its interfaces. Verified runtime coverage can be narrower than the compilation and definition checks.

## Cargo validation

Cargo transfers are on from v0.3.0 (mod 0.3.0, adapter 0.5.0). `tools/test_cargo.py` makes the Survival validation repeatable: it uses the same tool path as an MCP client, restores what it moves and can write a JSON report.

### Test world

On one ship or station with a Ship Companion Interface switched On, build and name these containers exactly:

| Name | Setup |
| --- | --- |
| `GridMCP Cargo A` | Source, conveyor-connected to B. Put at least 2 of one item in it, and a Large Steel Tube stack for the port-size case. |
| `GridMCP Cargo B` | Destination with free space, conveyor-connected to A. |
| `GridMCP Cargo Isolated` | A container with no conveyor connection to A. |
| `GridMCP Cargo Docked` | Optional: a container on a second ship you own, docked through a locked connector. |
| `GridMCP Cargo Small` | Optional: a container reached from A only through small conveyor tubes or ports. |
| `GridMCP Cargo Full` | Optional: a conveyor-connected container with room for less than A's test stack. |

### Run

1. Install the build under test (`./tools/Install-LocalTestMod.ps1`, with the game closed or at the main menu with `-AtMainMenu`), load the Survival world and point a config at `%APPDATA%\SpaceEngineers\Storage\SEShipMcpDev_SEShipMcp`.
2. Run, once powered and once with batteries off and no reactor:

   ```powershell
   python -B tools/test_cargo.py --config <local-config.json> --interface <interface-id> --report cargo.json
   ```

   The script runs an exact transfer A → B and back, an exact amount above the stack (refused), an "up to" amount above the stack (moves at most the stack, then back), a wrong unit (refused), a container without a conveyor route (refused), a connector-docked container, a large item through small conveyors (refused) and "up to" into a nearly full container. In a separate test world, `--auto` picks two unnamed cargo containers for A and B. It prints PASS, FAIL or SKIP per case. For the run without power add `--unpowered`: then every transfer must be refused with `conveyor_unavailable` and nothing may move.
3. Check by hand and write down the result: a conveyor sorter in the route set to block the item; the player moving items in the same inventory while a transfer runs; the ship parked with landing gear on a station.

### Results

In Survival on 2026-12-19, with cargo switched on in a test copy (station *Large Grid 8545* in *Red Ship v2*):

| Case | Powered | Without power |
| --- | --- | --- |
| Exact transfer A → B (1 kg iron ingots), then back | completed: source −1, destination +1 | refused: `conveyor_unavailable` |
| Exact amount above the stack | refused: `insufficient_stock` | refused: `conveyor_unavailable` |
| "Up to" above the stack | completed: moved the whole 93.000007 kg stack, not more, then back | refused: `conveyor_unavailable`, nothing moved |
| Wrong unit | refused: `invalid_amount` | refused: `invalid_amount` |
| Container without a conveyor route | refused: `conveyor_unavailable` | refused: `conveyor_unavailable` |

Afterwards A, B and the isolated container held exactly what they held before. The cargo code is unchanged since that run. To do with the v0.3.0 build before the Workshop upload: the docked, small-conveyor and nearly-full cases with the script, and the manual cases above.

## Release acceptance

`tools/test_release.py` checks the v0.3.0 changes on a live grid through MCP stdio, restores what it changes and prints PASS, FAIL or SKIP per case. Name the test blocks exactly: `GridMCP Light` (interior light or spotlight), `GridMCP Assembler` (any assembler in assembly mode), optionally `GridMCP Air Vent` and `GridMCP Test` (a programmable block whose script may be cleared and restored). Pass `--switch-to` with a second enabled interface for the cell-reference case. In a separate test world, `--auto` uses the first block of each type instead of named blocks; never use it on a save you care about.

```powershell
python -B tools/test_release.py --config <local-config.json> --interface <interface-id> --switch-to <second-id> --report release.json
```

It covers: falloff equal to the terminal, ranges and step of number properties, options or range of Int64 properties, `SetRadius` refused without a value and applied with one, custom data of a light read, written and restored, `list_recipes`, queueing a recipe outside the old eleven and removing it again, air vent oxygen level and status, an empty script reported as cleared, a cell reference after reselecting, and a second MCP session that continues with the same ship. Run it once on a grid **without** a programmable block: every case except the empty script must pass there.

## v0.3.0 verification

Automated, on 2026-12-19: the mod compiles against game 1.211.019, and every game API it uses that v0.2.2 did not use was checked against the mod script whitelist in `SpaceEngineers.Game.dll`. 36 adapter tests (16 runs in a row), the 3 C#–Python scenarios and the companion wizard tests pass.

Live and read only, on 2026-12-19 on a player's own save (a ship of 6,020 blocks in 9 grids, with 5 programmable blocks), dev mod 0.3.0 and adapter 0.5.0:

- `get_block_controls` on a light: `Radius` 1–20, default 3.6, step 0; `Falloff` 0–3; `Content`, `Font` and `alignment` with their options; `SetRadius` with 1 parameter and `SetColor` with 3.
- `SetRadius` without a value was refused with `parameter_required`; nothing changed.
- `get_block` reported light falloff 1.3, equal to the terminal, on three lamps where v0.2.2 reported 0.
- `read_custom_data` read the custom data of a light.
- Three air vents reported oxygen levels of 0.99 and 1 and the statuses `Pressurizing` and `Pressurized`.
- `list_recipes`: 24 recipes on a food processor; 1,553 blueprints on a large assembler, most of them block kits with several results (hence `include_blocks`, off by default since then).
- A second MCP session started right after the first continued with the same ship (`selection_restored`), and a `cell:` reference of an armour block stayed valid across it. Before the fix in adapter 0.5.0 that session first got `access_denied` for up to three seconds.

In a Survival test world (*Red Ship v2*: station *Large Grid 8545* with a second interface on *Small Grid 6980*), same day and versions:

- `tools/test_release.py --auto`: 16 of 16 cases passed on the final build. Among them: `SetRadius` with `[10.5]` changed the radius from 20 to 10.5 (then restored); custom data of a light written, read and restored; `list_recipes` with 77 item recipes and 1,551 entries with `include_blocks`; a `DetectorComponent` queued and removed again; an empty script reported as `cleared` with `compiled: false`, then the 18,063-character script restored; a `cell:` reference readable after switching to the other interface and back; a second MCP session continuing with the same station.
- `tools/test_cargo.py`, powered: exact transfer, refusal above the stack, "up to" (moved the whole 207-item stack, not more), wrong unit and no conveyor route all passed, and everything was moved back.
- `tools/test_cargo.py --unpowered`, batteries off: all five transfers refused (`conveyor_unavailable`, or `invalid_amount` for the wrong unit) and nothing moved.

Not covered yet: the docked, small-conveyor and nearly-full cargo cases (no such containers in the test world), a conveyor sorter, the player moving items during a transfer, and a ship on landing gear.

## v0.2.0 verification

- In offline Creative on 2026-12-18 the build with full terminal control loaded without compile errors, so the game's mod script whitelist accepts it, including writing `ProgramData`.
- `get_block_controls` read 18 properties and 15 actions of a programmable block. `set_property` and `apply_action` switched it off and on again. On an interior light, `Radius` beyond its range was clamped by the game and reported as `adjusted`; `Color` and `OnOff` read back exactly.
- `write_program` sent an 18,063-character script in 2 parts; `read_program` returned it unchanged, it reported `compiled: true`, and `run_program` returned its Echo output. A broken script reported `compiled: false` and its run was refused. The game passes no compiler messages to mods.
- After fixing coplanar faces, inside-out parts and the highlight section (the screen glass now has its own material), the blocks show no flickering and only the screen lights up when aimed at.
- Not yet verified live: grids docked through a connector.

## Transport v3 verification

- In game on 2026-12-18, a station with two enabled interfaces appeared once in the catalog, through the lower interface ID. With that interface Off, the station stayed in the catalog through the other ID; the selection revision was unchanged without a selection.
- Seven C# files compile against the installed 1.211.019 game assemblies. The asset check covers both interface definitions, the mod's own models, their battery construction stages and icons.
- All 17 adapter tests passed with the benchmark enabled. Its 1,000 simulated file exchanges measured 81.2 ms median and 85.8 ms p95.
- All three C#–Python scenarios passed, including disabled interfaces, code-free discovery and switching, direct lamp and assembler outcomes, and rejection of obsolete or malformed transport records.
- Codex and Claude Code each discovered the ten tools in isolated client configurations.
- Space Engineers loaded v3 in offline Creative. The new interface appeared automatically when placed. The game applied a direct lamp change, returned a completed command, and reported the matching enabled and working states. The test restored and reread the original lamp state.
- The native Off switch removed the only enabled interface from availability and detached the adapter. Both catalog access and a subsequent lamp-write request returned `access_denied`.
- The live assembler queue was readable. A steel-plate request was declined because another grid could share the ship's resource network. The positive production path still needs a live isolated grid, and the cargo gate still needs Survival validation.

## Earlier builds on game version 1.211.019

- The seven v2 C# files compiled with the installed game assemblies, and both definitions referenced available stock assets.
- The v2 Python suite passed 16 regular tests. Its 1,000 temporary-file exchanges with a simulated game peer measured a median of 79.0 ms and a p95 of 83.6 ms.
- Three linked C#–Python scenarios covered the no-grant path, discovery from neutral scope, switching with both acknowledgement orders, typed previews and rejection of malformed records.
- Codex and Claude Code both initialized the v2 adapter and discovered the eight discovery and inspection tools in isolated client configurations. Run `python -B tools/test_clients.py` to repeat discovery. Codex App Server needed to run outside the nested Windows sandbox in this environment.
- An initial offline Creative load of Red Ship v2 exposed a game whitelist error from `IFormattable`. The bridge writer now uses typed invariant numeric formatting, and the offline compilation and codec tests pass with that change.
- On the second load, Space Engineers accepted the transport v1 mod and displayed the companion controls on a placed large-grid block. Read-only pairing succeeded.
- The transport v1 live benchmark passed 1,000 read round trips with 1,630 accessible blocks, at 125.1 ms median and 126.6 ms p95. Read-only policy denied a lamp change and the game expired an unconfirmed preview.
- The v2 build also loaded in offline Creative. The same adapter connected without a pairing code, started unselected and switched between two released grids with 1,630 and 5,762 accessible blocks. The game rejected an unauthorized interface ID and a cursor and block reference from the previous ship. The adapter rejected a stale selection revision and a write on a read-only interface.
- The v2 live benchmark passed 1,000 read round trips on the 1,630-block grid at 125.3 ms median and 126.9 ms p95. Queue and inventory reads also succeeded.

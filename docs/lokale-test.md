# Local test and acceptance checklist

The mod target is Space Engineers 1 on Windows, game build 1.211.019. Use a separate offline world with only this mod during the first run. The small and large Ship Companion Interface blocks use the mod's own models in `mod/Models`. Each is an airtight full cube that mounts on every face; aim at the screen in the front bay and press F to open the terminal. They use the native On/Off switch and normal saved enabled state.

## Load locally

From the development checkout, compile the C# source and validate the definitions with the commands in the [README](../README.md). Copy the `mod/Data`, `mod/Models` and `mod/Textures` directories into a new local mod folder. Keep the compilation folder `Data/Scripts/SEShipMcp` intact.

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
| Topology | Attach a rotor, hinge and piston and confirm accessible mechanical subgrids are included. Check that membership changes invalidate the old selection revision and requests. Dock a separate grid with a connector or landing gear and verify that it stays outside the mechanical scope. Check merge, split and pasted-copy behavior. |
| Lights | Change one reviewed light and compare the result with Enabled and Working in the terminal. Turn the companion interface Off, repeat the request, and verify that the light retains its last state. |
| Production | In Survival, queue a reviewed component on a functional assembler in assembly mode. Compare the request, accepted queue and actual delivery. Repeat with no materials, no power, a changed queue, disassembly mode and a shared conveyor network. |
| Cargo | Test capability gating on the development build. Before enabling the gate in a candidate build, verify direction and filters, port size, conveyor power, capacity, excluded and docked grids, item units, partial requests, concurrent moves and conservation. Native navigation remains a separate feasibility check. |
| Transport and scale | Measure 1,000 successful live reads, including median and p95. Test interrupted writes, stale contacts, world pauses, version mismatch and duplicate IDs. Compare simulation speed and query latency on the same 1,000- and 10,000-block worlds with and without the mod. |

Record the game version, active mods, world settings, scenario, expected and actual results, timing and relevant error records. Keep personal ship names out of test reports.

## Initial coverage

| Definitions or ModAPI interfaces | Inspection | Available writes |
| --- | --- | --- |
| Real slim blocks, including armor | Definition, grid cell and orientation, build progress, integrity and damage | — |
| Accessible terminal and functional blocks | Name, group membership, inventory measurements, enabled, functional and working | — |
| Eight stock interior light and reflector definitions | Radius in m, intensity, falloff, enabled and working | Enabled |
| Battery or gas tank | Battery charge in MWh, input and output in MW, tank capacity and contents in L | — |
| Accessible ship controller on the anchor grid | Velocity, gravity and physical mass with world-frame vectors | — |
| Stock basic, full and industrial assemblers | Mode, queue, progress and activity | Append a reviewed, one-item-per-run component recipe |
| Accessible inventories | Stack IDs, item definitions, exact quantities and units | Validation gate disabled |

An unrecognized block retains the inspection fields supported by its interfaces. Verified runtime coverage can be narrower than the compilation and definition checks.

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

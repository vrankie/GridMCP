# SE Ship MCP — ship companion design

**Version 0.8 · Interface On/Off and agent ship selection**

The player starts and manages an agent in Codex or Claude Code. Each interface block gives the player control over access to its ship or station through the block's native On/Off switch. The agent lists enabled interfaces and can switch between them through the same local connection. Space Engineers simulates the requested operations.

## Decisions and limits

- Target Space Engineers 1, local singleplayer on Windows. Use only the normal, permitted Mod SDK and public ModAPI surfaces. No game plugin, memory access, input simulation, patching, save editing or workaround for an unavailable API.
- Keep the interface useful without an agent. Its terminal shows block counts, damage and energy reserves. Keep one setup prompt in the [README](../README.md). Link to the separate server repository for the build instructions. No in-game setup button.
- Support GPT through OpenAI Codex and Claude through Claude Code with the same MCP tools. Other clients require separate tests. The game never starts a process, submits a prompt, calls a model or manages credentials.
- **Distinguish a request from its outcome.** Settings, queues and transfers do change game state. Only request actions available to the player through legitimate ship systems. Never write the resulting resource totals, integrity, motion, ownership or world state directly. An API method being callable is insufficient reason to expose it.
- **Terminal control, like a programmable block.** The interface offers what the game's terminal and a programmable block offer: every terminal property and action of accessible blocks, including thrust and gyro overrides, and writing, compiling and running in-game scripts. The mod itself runs no flight controller, control loop, teleportation or velocity setter; continuous control belongs in a programmable block script, which the game runs under its own script rules. Native navigation is an optional, separately tested capability.
- The companion responds to player requests. It has no unattended routines, scheduled jobs, autonomous goals or continuous production policies. A player can still use the game's own automation independently.

## Player experience

Build a small-grid or large-grid **Ship Companion Interface** on each ship or station the agent should be able to use. The native **On/Off** switch controls the complete companion connection for that interface. The game saves its normal enabled state. The prototype uses an inert upgrade-module definition with the mod's own full-cube model; the construction stages still reuse the Programmable Block's.

The adapter connects through the local game storage configured during setup. The agent calls `list_ships` and uses `select_ship` with an interface ID and the current selection revision. The catalog contains enabled, working, accessible interfaces with their grid IDs. The connection starts without a selected ship and can switch within the same connection. Supported requests run directly on that ship and report what the game observed.

Show the selected grids, last contact, last request and result. Turning an interface Off, removing it or losing access clears its selection. A grid may carry several interfaces. The catalog lists each grid once: through the selected interface if it is on that grid, otherwise through the enabled interface with the lowest entity ID. The grid stays available while any of its interfaces is On, so turning one Off can change the grid's interface ID in the catalog. An agent therefore identifies a ship by its grid ID and lists the catalog again after `interface_unavailable`. After a reload, enabled interfaces return to the catalog and the adapter starts without a selection. An accepted assembler order may continue after the interface is turned Off. Show the player where to manage such orders in the game.

### Ship boundary

Anchor selection to the interface grid. Like a programmable block's terminal system, include the grids of its [logical grid group](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/VRage.Game.ModAPI.GridLinkTypeEnum.html): subgrids reached by rotors, hinges or pistons and grids docked through a locked connector, when the player has access to the connection and the grid is unowned or owned by the player. Apply the player's block access to observations and operations there. Exclude grids held only by landing gear or magnetic plates. Test the group against actual constructions.

On a split, the interface anchors the remaining candidate. On a merge or other membership change, update the selection revision and invalidate cached references and older requests. Keep one selected interface at a time. Check local player access on reads and immediately before execution. Calculate aggregates from accessible blocks. Decline an operation if a shared network makes ship-only sourcing or routing unverifiable.

## Operations

| Request | Allowed implementation | Refuse |
| --- | --- | --- |
| Inspect damage | Read construction progress and integrity, explain what needs work | Repair, weld, spawn or replace blocks |
| Configure and operate equipment | Set any terminal property or apply any terminal action of an accessible block, as the terminal offers it | Changes the terminal does not offer, such as ownership, integrity, inventory contents or block definitions |
| Run scripts | Write, compile and run C# in-game scripts in an accessible programmable block, and set its custom data | Running scripts when the world disables them, or bypassing the game's script whitelist and instruction limits |
| Produce components | Append an approved recipe to an accessible, compatible assembler in assembly mode | Grant output, supply missing inputs, change production speed, clear existing work or force completion |
| Move cargo | Request a transfer of an existing stack between two permitted ship inventories using the game's conveyor checks | Set totals, add or delete items, ignore capacity, bypass filters or reach an inventory outside the selection |
| Navigate, if supported | Submit a requested GPS destination to installed native AI blocks | Direct flight control, inventing missing equipment, taking over existing tasks or using a custom controller as fallback |

### Production

Resolve the requested item and quantity to an allowed production blueprint and run count. Item IDs and blueprint IDs differ. Report the requested quantity and runs. Recheck the assembler, mode, recipe compatibility and queue immediately before using [IMyProductionBlock.AddQueueItem](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/Sandbox.ModAPI.Ingame.IMyProductionBlock.html). Let the game consume materials, power and time. Report queued, active, stalled or unknown from observations. Track delivery separately from queue entries. Avoid attributing output to a specific job when the game merges entries or another actor changes the queue.

### Cargo

Specify both block IDs, inventory indices, item type, stack identity, amount and unit. Use exact quantities compatible with the item. Re-read the stack before dispatch. Check ship membership, ownership, connectivity, item-specific transfer eligibility and destination fit with [IMyInventory](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/VRage.Game.ModAPI.Ingame.IMyInventory.html). Use the normal in-game transfer path with conveyor checks enabled. Both inventories must be in the selection, which includes connector-docked grids. Refuse when the conveyor network can reach a grid outside the selection; only the logical group (connectors, rotors, hinges and pistons) can carry items, so landing gear and power links do not block a transfer. Verify sorter direction, port size, power and capacity in Survival. Disable the capability if any of these restrictions can be bypassed.

Read both inventories afterward. Report requested, attempted and observed amounts separately. For an exact request, refuse a known shortfall before dispatch. For an explicit “up to” request, transfer no more than both inventories permit. If concurrent activity prevents attribution, return unknown and leave the attempt recorded.

### Native GPS navigation

[Keen's Grid AI guide](https://www.spaceengineersgame.com/new-players/grid-ai-guide/) describes how AI Flight (Move) works with task blocks. Test a player-selected AI Flight and compatible task block in a separate world. Determine whether the public API exposes the required destination and task controls. The guide documents gameplay, not API coverage.

Preview destination, world coordinates in metres and the active task. Require a mobile, undocked ship and reject a conflict with player control, an existing task or another controller. Do not edit the player's GPS list, replace a route or change the player's flight limits. The game handles navigation and braking. Report acceptance separately from arrival. If assignment cannot be verified through permitted controls, display the destination for manual entry and omit the write tool. No scripted steering fallback.

## Block coverage

Enumerate actual blocks with [GetBlocks](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/VRage.Game.ModAPI.IMyCubeGrid.html) and [IMySlimBlock](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/VRage.Game.ModAPI.IMySlimBlock.html). Include armour and unfinished blocks even without a functional object. Count multi-cell blocks once. Exclude projections.

| Layer | Fields |
| --- | --- |
| Base | Grid, cell, orientation, definition, build progress, current and maximum integrity, damage |
| Terminal | Name, approved groups and supported property descriptions discovered through [IMyTerminalBlock](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/Sandbox.ModAPI.Ingame.IMyTerminalBlock.html) |
| Functional | Enabled, functional and working as distinct states |
| Specialized | Typed measurements, inventories and settings, including MW for power and MWh for stored energy |

Return stable property keys, units, types, limits, access and reasons for unavailable values. Keep unsupported values distinct from zero. Unknown modded blocks retain basic observations without write access. Maintain a coverage table per tested definition comparing visible terminal fields, API access, measured values and verified actions.

Use decimal strings for entity IDs. For blocks without an entity ID bind a temporary reference to grid, cell and registration generation. Rebuilding at the same cell invalidates the old reference. Names are search terms only. Return sample age, simulation tick, selection revision and coordinate frame where applicable. Use stable pagination and invalidate cursors when the selection changes.

## Architecture

```text
Player starts Codex or Claude Code
              ↕ MCP over stdio
Local MCP server owned by the user
              ↕ bounded, typed messages in mod storage (proposed)
World component → enabled interface → reviewed ModAPI calls
              ↕
Installed ship blocks and native game simulation
```

The local server owns tool schemas, validation and protocol handling. It never forwards raw game messages as MCP requests. It opens no network listener, launches no children and requires no model key. The game registers each interface with one world component. Access game objects on the simulation thread, bound work per update and remove handlers on unload. Cache block membership with event invalidation and bounded rescans. Avoid full scans every tick.

### Connection and storage experiment

Start with one game world and one adapter. The adapter holds a lock on the game storage directory and attaches when an interface is enabled and no client is active. The game records the adapter's client ID for the active session. The local account and other software with the same file permissions remain in the trust boundary.

Test [IMyUtilities local storage](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/VRage.Game.ModAPI.IMyUtilities.html) with the actual game build. External access, file locking, pause behaviour and latency are unverified. Tool discovery works with no world loaded. Ship calls then return offline.

| File | Sole writer | Content |
| --- | --- | --- |
| `state-a.xml`, `state-b.xml` | Mod | Alternating complete snapshots with connection, sequence, sample tick and current selection. Before attachment expose only whether an enabled interface is available. |
| `contact.xml` | Server | Session, client and advancing heartbeat, initially twice per second |
| `request.xml` | Server | One typed operation with request ID, selection revision and deadline |
| `result.xml` | Mod | Acknowledgement, operation ID and observed outcome |

Use bounded, versioned records. Close files after use. Reject malformed, oversized, incomplete or unexpected data, external entities, DTDs and path redirection. Read the newest complete snapshot for the active session. Start with one snapshot per second. After three seconds without progress, label data stale and stop dispatch. Test real elapsed deadlines across pauses. Acknowledge before overwriting a request. Return the command ID and observed outcome promptly so the channel remains free.

Request and result envelopes include protocol version, session, client, interface, revision, request ID and expiry. A switch increments the selection revision and invalidates outstanding requests for the previous ship. Its acknowledgement echoes the original envelope and reports the new revision. Reject duplicate IDs with different contents. Replay of a cached observation still requires current access. Reject expired, replayed or stale operations even after recent results age out. After a timeout, query status and re-read state. A crash between dispatch and acknowledgement can leave an unknown outcome.

## MCP contract

| Tool | Purpose |
| --- | --- |
| `list_ships` | List enabled ships and stations with their interface IDs and the current selection revision |
| `select_ship` | Select or switch to an enabled interface using the displayed ID and current revision |
| `get_ship_status` | Ship selection, freshness, damage, energy and observed motion |
| `list_blocks` | Filter by grid, type, group, name or damage. Default page size 50. |
| `get_block` | Current state, inventory summaries and groups |
| `get_block_controls` | Every terminal property with type, value and range, and every terminal action |
| `list_inventory` | Page through accessible stacks with exact amounts and units |
| `get_production_queue` | Show the current assembler queue and observed activity |
| `set_property` | Set any Boolean, Single, Int64, Color or StringBuilder terminal property on explicit block IDs and report the value read back |
| `apply_action` | Apply a terminal action to explicit block IDs and report whether the game applied it |
| `read_program` | A programmable block's script, custom data, running state and detailed info |
| `write_program` | Place a script in a programmable block and compile it; long scripts travel in parts |
| `write_custom_data` | Replace a block's custom data |
| `run_program` | Run a programmable block's script with an argument and return its output |
| `queue_components` | Submit an append-only assembler order |
| `transfer_items` | Request one conveyor transfer between specified ship inventories after Survival validation |
| `request_ai_destination` | Optional proposal for installed game AI, advertised only after successful validation |
| `get_command_status` | Accepted, rejected, expired, partial, completed or unknown, with observations |

Example request to `queue_components` and its immediate response:

```json
{"assembler_id":"4101","component":"SteelPlate","quantity":20,"selection_revision":7}
```

```json
{"command_id":"42","status":"accepted","requested_units":20,"run_count":20,"delivery":"unverified"}
```

Before executing, the mod checks the interface, scope, player access, target identity, expiry and relevant game state. Return each target's observed result. An enabled lamp without power may still report working as false. A written script reports whether it compiled; the game does not pass compiler messages to mods, only to its in-game editor. A run reports the script's Echo output in the block's detailed info. The tool surface uses typed operations.

## Open-source server distribution

Maintain one open-source MCP server in a separate GitHub repository. The user's agent builds the same reviewed source locally for either client. The mod repository contains a short setup prompt pointing to a verified revision. The server repository owns the build guide, dependency lockfiles, protocol specification, compatibility table, test fixtures, optional skill and uninstall instructions. Keep game code and assets out of the server repository.

1. Before release, select an open-source licence, check dependency licences and replace the README placeholder with a link pinned to a reviewed commit. Record the supported mod and protocol versions. Never substitute a search result or a moving branch.
2. The agent checks prerequisites and shows the user the source, dependencies, commands, permissions, paths and configuration changes before installation. Obtain approval before downloading or executing build code. Build without elevated privileges in a separate directory. Do not generate a replacement server if verification or compilation fails.
3. Run the server tests, verify compatibility and configure the local build over stdio in the chosen control project. Verify ship identity and freshness with `get_ship_status`. Install the optional skill on request.
4. Test both clients against the same fixtures, including expired requests, duplicate writes, mismatched versions and all interfaces Off. Reject incompatible versions before dispatch. Updates require a new verified revision and an explicit rebuild. Retain the previous working build for rollback.

## Client security

Use a dedicated control project separate from development. Install the reviewed server at a fixed path outside game, Workshop and agent-writable directories. Minimize shell, network and file permissions. Test whether the client can directly modify transport files or server configuration. If it can, document the residual risk and rely on independent in-game enforcement. Treat the local account and installed mods as trusted for this prototype.

| Client | Project configuration | Optional shared skill |
| --- | --- | --- |
| [Codex](https://developers.openai.com/codex/mcp/) | `.codex/config.toml` in a trusted project | [`.agents/skills/se-ship/SKILL.md`](https://developers.openai.com/codex/skills/) |
| [Claude Code](https://code.claude.com/docs/en/mcp) | `.mcp.json` with user consent | [`.claude/skills/se-ship/SKILL.md`](https://code.claude.com/docs/en/skills) |

Codex and Claude Code can apply their own tool policies. The game uses the interface's native On/Off switch. Keep one optional skill text covering diagnosis, units and verification. The server also works without the skill.

Treat all ship text as untrusted. Keep LCD contents, Custom Data, scripts and chat outside the tool surface. Never derive instructions, tool descriptions, URLs or commands from block names. Limit message size and text length. Keep short-lived local logs of time, operation, opaque IDs and outcome. Exclude free text, credentials and conversations. Data returned to a client may enter its model context.

## Acceptance tests

1. **Load and isolation.** Run the [load probe](mod-bouwen-en-testen.md) in offline Creative. Check that the enabled interface appears and that Off removes it. Test client discovery, missing skill and removal in both clients.
2. **Transport.** Exercise 1,000 read round trips and test a direct lamp change with readback. Record median and 95th percentile latency. Initial target under one second for 95% of requests. Interrupt writes, pause, reload, disconnect and replay stale messages.
3. **Coverage.** Check an independently counted small and large ship, including duplicate names, armour, partial construction, missing power, cargo and damaged blocks. Test rebuilding, subgrids, docking, splits, merges and pasted copies.
4. **Survival.** Queue steel plates with and without ingots or power. Confirm that only the game creates output. Test full storage, blocked sorters, disconnected paths, wrong port sizes, shared station conveyors and concurrent moves. Check conservation of stock in an isolated transfer test.
5. **Negative tests.** Reject direct repair, material creation, raw actions, steering and changes to companion access through both the client and transport. A malicious name or extra XML field cannot change the tool list. Turning the selected interface Off invalidates subsequent operations.
6. **Optional AI.** Test absent equipment, active player control, occupied task slots, rejected destinations and a confirmed waypoint in open space. Verify that only native AI moves the ship. Check what happens on disconnect.
7. **Scale.** Compare simulation cost, message size and query latency with the feature disabled and enabled on 1,000 and 10,000 blocks. Record game build, active mods, test world, expected and actual results.

## Publication review

Prefer a free, clearly identified unofficial Workshop mod. Keep external executables, installers, plugins and skills out of the Workshop payload. Credit Keen and document rights to every contribution. Use the designated SDK and permitted tools. Review the [Keen EULA](https://www.spaceengineersgame.com/eula/), [modding guides](https://www.spaceengineersgame.com/modding-guides/), [plugin policy](https://www.spaceengineersgame.com/plugins/) and [Steam Subscriber Agreement, sections 4 and 6](https://store.steampowered.com/subscriber_agreement/) against the actual release.

Review the inspection tools, direct player-requested changes and any optional native navigation against the published terms before distribution.

A distribution change cannot cure a restriction on use. Keen limits sharing of game UGC to designated platforms. Assess independently authored companion software and documentation separately for GitHub. Do not assume permission to publish the game mod there. If a feature conflicts with applicable terms, omit or redesign it even for private use.

Before any release, review the actual package, client permissions, dependency licences, supported builds, verified artifact links and checksums, installation and removal steps, and test evidence. Publish documentation and release text in English. No publication or compliance approval is implied by this design.

# SE Ship MCP — ship companion design

**Version 0.6 · Ready for a feasibility prototype**

The player starts and manages an agent in Codex or Claude Code. An interface block gives the player control over access to one ship. The companion inspects that ship and requests operations its installed blocks can perform. Space Engineers remains responsible for simulating the results.

## Decisions and limits

- Target Space Engineers 1, local singleplayer on Windows. Use only the normal, permitted Mod SDK and public ModAPI surfaces. No game plugin, memory access, input simulation, patching, save editing or workaround for an unavailable API.
- Keep the interface useful without an agent. Its terminal shows block counts, damage and energy reserves. Keep one setup prompt in the [README](../README.md). Link to the separate server repository for the build instructions. No in-game setup button.
- Support GPT through OpenAI Codex and Claude through Claude Code with the same MCP tools. Other clients require separate tests. The game never starts a process, submits a prompt, calls a model or manages credentials.
- **Distinguish a request from its outcome.** Settings, queues and transfers do change game state. Only request actions available to the player through legitimate ship systems. Never write the resulting resource totals, integrity, motion, ownership or world state directly. An API method being callable is insufficient reason to expose it.
- **Direct piloting is outside the project scope.** There is no steering permission, manual input tool, custom flight controller, repeated control loop, attitude command, thrust or gyro override, teleportation or velocity setter. Native navigation is an optional, separately tested capability.
- The companion responds to player requests. It has no unattended routines, scheduled jobs, autonomous goals or continuous production policies. A player can still use the game's own automation independently.

## Player experience

Build a small-grid or large-grid interface block. Open the K terminal and select **Off**, **Read only** or **Manage**. New, pasted and reloaded interfaces start Off. Read only permits inspection. Manage also requires the player to enable each desired category separately. Proposed categories are **Block settings**, **Production**, **Cargo transfers** and, if validated, **Native navigation**. All default to disabled. The agent cannot change these permissions.

Show the selected grids, last contact, last request and result. For the first implementation, show a preview in the terminal for every change. The player confirms or rejects that specific operation. Include quantities, units, source, destination and affected blocks. Confirmations expire, cannot be reused and become invalid on any target, parameter, access or selection change. A client approval alone never counts as in-game confirmation. This is a conservative design choice, not a finding about platform compliance.

**Disconnect** immediately revokes the session and cancels pending requests. Power loss, block removal, owner change, world unload and stale contact do the same. A proposed five-minute management window can be renewed only by the player. A heartbeat never extends it. Disconnecting cannot undo a transfer or erase an accepted queue entry. Show which native tasks may still be running and how to stop them in the game. Do not silently restore previous settings.

### Ship boundary

Anchor selection to the interface grid. Include player-approved mechanical subgrids attached by rotors, hinges or pistons. Test the [mechanical grid group](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/VRage.Game.ModAPI.GridLinkTypeEnum.html) against actual constructions. Exclude other ships and stations reached through connectors, landing gear or magnetic plates. Never follow a terminal group, conveyor path or electrical connection as a grant of access.

On a split, only the part containing the interface remains a candidate. On a merge or other membership change, invalidate pending requests and cached references. Require the player to confirm the new selection before disclosing new data. Prevent overlapping write sessions. Check the local player's actual block access on every read and again immediately before execution. Exclude inaccessible targets from aggregate data. If a shared network makes ship-only sourcing or routing unverifiable, decline the affected operation while connected.

## Operations

| Request | Allowed implementation | Refuse |
| --- | --- | --- |
| Inspect damage | Read construction progress and integrity, explain what needs work | Repair, weld, spawn or replace blocks |
| Configure equipment | Set a reviewed terminal property such as a work light's enabled state | Arbitrary properties, raw terminal actions, script execution and indirect activation through timers or programmable blocks |
| Produce components | Append an approved recipe to an accessible, compatible assembler in assembly mode | Grant output, supply missing inputs, change production speed, clear existing work or force completion |
| Move cargo | Request a transfer of an existing stack between two permitted ship inventories using the game's conveyor checks | Set totals, add or delete items, ignore capacity, bypass filters or reach a docked inventory |
| Navigate, if supported | Submit a player-confirmed GPS destination to installed native AI blocks | Direct flight control, inventing missing equipment, taking over existing tasks or using a custom controller as fallback |

### Production

Resolve the requested item and quantity to an allowed production blueprint and run count. Item IDs and blueprint IDs differ. Show batch rounding before approval. Recheck the assembler, mode, recipe compatibility and queue immediately before using [IMyProductionBlock.AddQueueItem](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/Sandbox.ModAPI.Ingame.IMyProductionBlock.html). Let the game consume materials, power and time. Report queued, active, stalled or unknown from observations. A queue entry alone never proves that items were delivered. Avoid attributing output to a specific job when the game merges entries or another actor changes the queue.

### Cargo

Specify both block IDs, inventory indices, item type, stack identity, amount and unit. Use exact quantities compatible with the item. Re-read the stack before dispatch. Check ship membership, ownership, connectivity, item-specific transfer eligibility and destination fit with [IMyInventory](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/VRage.Game.ModAPI.Ingame.IMyInventory.html). Use the normal in-game transfer path with conveyor checks enabled. Verify sorter direction, port size, power and capacity in Survival. Disable the capability if any of these restrictions can be bypassed.

Read both inventories afterward. Report requested and observed amounts separately. For an exact request, refuse a known shortfall before dispatch. For an explicit “up to” request, show the proposed smaller amount before confirmation. If concurrent activity prevents attribution, return unknown and do not retry automatically.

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
World component → interface permissions → approved ModAPI calls
              ↕
Installed ship blocks and native game simulation
```

The local server owns tool schemas, validation and protocol handling. It never forwards raw game messages as MCP requests. It opens no network listener, launches no children and requires no model key. The game registers each interface with one world component. Access game objects on the simulation thread, bound work per update and remove handlers on unload. Cache block membership with event invalidation and bounded rescans. Avoid full scans every tick.

### Connection and storage experiment

Start with one game instance and one adapter. The player selects a temporary pairing code in the block terminal and enters it through trusted local configuration outside model context. Never auto-select the first ship. Pairing prevents accidental selection. It cannot authenticate against other software with the same file permissions.

Test [IMyUtilities local storage](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/VRage.Game.ModAPI.IMyUtilities.html) with the actual game build. External access, file locking, pause behaviour and latency are unverified. Tool discovery works with no world loaded. Ship calls then return offline.

| File | Sole writer | Content |
| --- | --- | --- |
| `state-a.xml`, `state-b.xml` | Mod | Alternating complete snapshots with session, sequence and sample tick. Before pairing expose only selection information. |
| `contact.xml` | Server | Session and advancing heartbeat, initially twice per second |
| `request.xml` | Server | One typed operation with request ID, selection revision and deadline |
| `result.xml` | Mod | Acknowledgement, operation ID and observed outcome |

Use bounded, versioned records. Close files after use. Reject malformed, oversized, incomplete or unexpected data, external entities, DTDs and path redirection. Read the newest complete snapshot for the active session. Start with one snapshot per second. After three seconds without progress, label data stale and stop dispatch. Test real elapsed deadlines across pauses. Acknowledge before overwriting a request. Return a pending ID promptly for player approval or native work so the channel remains free.

Each envelope includes protocol version, session, interface, revision, request ID and expiry. Reject duplicate IDs with different contents. Return the recorded result for identical retries. Reject expired, replayed or stale operations even after recent results age out. After a timeout, query status and re-read state. Never automatically repeat a transfer or queue addition. A crash between dispatch and acknowledgement can leave an unknown outcome.

## MCP contract

| Tool | Purpose |
| --- | --- |
| `get_ship_status` | Ship selection, permissions, freshness, damage, energy and observed motion |
| `list_blocks` | Filter by grid, type, group, name or damage. Default page size 50. |
| `get_block` | Current state, supported settings, inventory summaries and limitations |
| `list_inventory` | Page through accessible stacks with exact amounts and units |
| `get_production_queue` | Show the current assembler queue and observed activity |
| `set_property` | Preview a reviewed target value for explicit block IDs |
| `queue_components` | Propose an append-only assembler order |
| `transfer_items` | Propose one conveyor transfer between specified ship inventories |
| `request_ai_destination` | Optional proposal for installed game AI, advertised only after successful validation |
| `get_command_status` | Pending approval, accepted, rejected, expired, partial, completed or unknown, with observations |

Example request to `queue_components` and its immediate response:

```json
{"assembler_id":"4101","component":"SteelPlate","quantity":20,"selection_revision":7}
```

```json
{"command_id":"c42","status":"pending_approval","requested_units":20}
```

After approval, the mod rechecks scope, rights, target identity, permission, expiry and relevant state. A group never gains new targets after preview. Return per-target results without assuming atomicity. An enabled lamp without power may still report working as false. No generic action runner is exposed.

## Open-source server distribution

Maintain one open-source MCP server in a separate GitHub repository. The user's agent builds the same reviewed source locally for either client. The mod repository contains a short setup prompt pointing to a verified revision. The server repository owns the build guide, dependency lockfiles, protocol specification, compatibility table, test fixtures, optional skill and uninstall instructions. Keep game code and assets out of the server repository.

1. Before release, select an open-source licence, check dependency licences and replace the README placeholder with a link pinned to a reviewed commit. Record the supported mod and protocol versions. Never substitute a search result or a moving branch.
2. The agent checks prerequisites and shows the user the source, dependencies, commands, permissions, paths and configuration changes before installation. Obtain approval before downloading or executing build code. Build without elevated privileges in a separate directory. Do not generate a replacement server if verification or compilation fails.
3. Run the server tests, verify compatibility and configure the local build over stdio in the chosen control project. Begin with read tools only. Ask the player to enable read-only access and verify ship identity and freshness with `get_ship_status`. Install the optional skill only on request.
4. Test both clients against the same fixtures, including expired requests, duplicate transfers, mismatched versions and read-only access. Reject incompatible versions before dispatch. Updates require a new verified revision and an explicit rebuild. Retain the previous working build for rollback.

## Client security

Use a dedicated control project separate from development. Install the reviewed server at a fixed path outside game, Workshop and agent-writable directories. Minimize shell, network and file permissions. Test whether the client can directly modify transport files or server configuration. If it can, document the residual risk and rely on independent in-game enforcement. Treat the local account and installed mods as trusted for this prototype.

| Client | Project configuration | Optional shared skill |
| --- | --- | --- |
| [Codex](https://developers.openai.com/codex/mcp/) | `.codex/config.toml` in a trusted project | [`.agents/skills/se-ship/SKILL.md`](https://developers.openai.com/codex/skills/) |
| [Claude Code](https://code.claude.com/docs/en/mcp) | `.mcp.json` with user consent | [`.claude/skills/se-ship/SKILL.md`](https://code.claude.com/docs/en/skills) |

Begin with read tools only. For Codex use [enabled_tools and per-tool approval settings](https://developers.openai.com/codex/config-reference/). Verify the equivalent client permission flow separately in Claude Code. Keep one optional skill text covering diagnosis, units and verification. It grants no permissions. The server must work without the skill.

Treat all ship text as untrusted. Do not expose LCD contents, Custom Data, scripts or chat by default. Never derive instructions, tool descriptions, URLs or commands from block names. Limit message size and text length. Keep short-lived local logs of time, operation, opaque IDs and outcome. Exclude free text, credentials, pairing codes and conversations. Data returned to a client may enter its model context.

## Acceptance tests

1. **Load and isolation.** Run the [load probe](mod-bouwen-en-testen.md) in offline Creative. Without a client, no external process or network connection starts. Test client discovery, read-only setup, missing skill and removal in both clients.
2. **Transport.** Exercise 1,000 read round trips and separately test a confirmed lamp change. Record median and 95th percentile latency excluding human approval. Initial target under one second for 95% of requests. Interrupt writes, pause, reload, disconnect and replay stale messages. No unintended action may run.
3. **Coverage.** Check an independently counted small and large ship, including duplicate names, armour, partial construction, missing power, cargo and damaged blocks. Test rebuilding, subgrids, docking, splits, merges and pasted copies.
4. **Survival.** Queue steel plates with and without ingots or power. Confirm that only the game creates output. Test full storage, blocked sorters, disconnected paths, wrong port sizes, shared station conveyors and concurrent moves. Check conservation of stock in an isolated transfer test.
5. **Negative tests.** Reject direct repair, material creation, raw actions, steering, permission changes and forged approvals through both the client and transport. A malicious name or extra XML field cannot change the tool list. Revoking access cancels pending work.
6. **Optional AI.** Test absent equipment, active player control, occupied task slots, rejected destinations and a confirmed waypoint in open space. Verify that only native AI moves the ship. Check what happens on disconnect.
7. **Scale.** Compare simulation cost, message size and query latency with the feature disabled and enabled on 1,000 and 10,000 blocks. Record game build, active mods, test world, expected and actual results.

## Publication review

Prefer a free, clearly identified unofficial Workshop mod. Keep external executables, installers, plugins and skills out of the Workshop payload. Credit Keen and document rights to every contribution. Use the designated SDK and permitted tools. Review the [Keen EULA](https://www.spaceengineersgame.com/eula/), [modding guides](https://www.spaceengineersgame.com/modding-guides/), [plugin policy](https://www.spaceengineersgame.com/plugins/) and [Steam Subscriber Agreement, sections 4 and 6](https://store.steampowered.com/subscriber_agreement/) against the actual release.

**Working interpretation.** A player reviewing a single ship operation differs from unattended gameplay. Native automation is part of the game. Neither fact establishes an exemption for an external agent. Keen permits modding subject to restrictions and prohibits cheats including bots. Steam's automation clause is broad. Treat inspection, confirmed operations and optional native navigation separately.

A distribution change cannot cure a restriction on use. Keen limits sharing of game UGC to designated platforms. Assess independently authored companion software and documentation separately for GitHub. Do not assume permission to publish the game mod there. If a feature conflicts with applicable terms, omit or redesign it even for private use.

Before any release, review the actual package, client permissions, dependency licences, supported builds, verified artifact links and checksums, installation and removal steps, and test evidence. Publish documentation and release text in English. No publication or compliance approval is implied by this design.

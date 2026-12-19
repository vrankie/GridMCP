# Changelog

GridMCP has two parts: the **mod** on the [Steam Workshop](https://steamcommunity.com/sharedfiles/filedetails/?id=3858456865) and the **adapter** from the [GitHub releases](https://github.com/vrankie/GridMCP/releases). Each release names the part it changes. Full release notes are in [release/](release/).

## v0.3.0 – not yet released (mod 0.3.0 and adapter 0.5.0)

Update the mod and the adapter together. Nothing in this release needs a programmable block.

- **New:** `transfer_items` moves items between inventories through the conveyor system, like the terminal. It reports the requested, attempted and observed amounts and refuses a transfer the game has no conveyor route for.
- **New:** `queue_components` takes every blueprint the assembler can make, as the game decides (`CanUseBlueprint`): all components, also ammunition, tools and modded recipes, on every assembler type including modded assemblers and survival kits. Cooperative and repeat mode are reported instead of refused. Name a recipe by its item, its blueprint subtype or its blueprint ID.
- **New:** `list_recipes` lists the blueprints an assembler can make, with results, prerequisites and production time. With `include_blocks` it also lists the game's block kits, which queue all components of one block.
- **New:** `remove_queue_items` removes a queue line (or part of it) by its `queue_id`, or clears the queue.
- **New:** `read_custom_data` reads the custom data of any terminal block; `get_block` reports its length.
- **New:** `get_block_controls` reports minimum, maximum, default and step for number properties, the options of drop-down lists, and how many values an action needs.
- **New:** `apply_action` takes `parameters` for actions such as `SetRadius`, `SetColor` and `SetHudText`. Such an action without a value is refused with `parameter_required`; it was reported as applied while nothing changed.
- **New:** the selection survives a handover between MCP sessions and a paused world: the adapter selects the last ship again by itself and `get_ship_status` reports `selection_restored`. A write with the old revision gets `selection_changed` with the current `interface_id` and `selection_revision`.
- **Fixed:** `cell:` references of armour and other cube-only blocks expired after every reselection. They are now `cell:<grid>:<x>:<y>:<z>` and stay valid while the block stays in its cell; a reference in the old format gets `reference_expired`.
- **Fixed:** `get_block` reports a light's radius, intensity and falloff as the terminal shows them; falloff read 0 before.
- **Fixed:** writing an empty script reports `cleared` and `compiled: false` instead of claiming that it compiled.
- **New:** `get_block` reports an air vent's room oxygen level (0 to 1), its status, whether it depressurizes and whether the room can be pressurized.
- **New:** `get_ship_status` reports `adapter_version` and `mod_version`.
- **Changed:** the Ship Companion Interface costs more to build. Large grid: 8 computers and 2 superconductors; small grid: 4 computers and 1 superconductor. Large steel tubes are no longer needed.
- **New:** the [companion folder](companion/README.md): a ready-made project that makes Claude Code or Codex a ship companion, with a setup wizard for its name, language, tone and home ship.
- **Removed:** the hidden experimental cargo mode and `cargo_transfers_validated` in the status.

## v0.2.2 – 2026-12-19 (adapter 0.4.2)

- **Fixed:** `apply_action` refused action IDs with backslashes or spaces, such as the Emotion Controller's `Textures\Models\Emotes\Neutral.dds`. It now accepts any action ID up to 64 characters.
- **Changed:** `queue_components` is marked as not destructive, so Codex no longer asks before adding to an assembler queue. The tools that overwrite or trigger something are marked as destructive.
- **Docs:** how to stop Codex from asking for tools you trust, and what that allows.

## v0.2.1 – 2026-12-19 (adapter 0.4.1)

- **Fixed:** a new MCP session could not connect while an earlier session's adapter was still running (`storage_unavailable`). The first tool call of the new session now takes the connection over in about three seconds; the earlier session gets it back when it is used again. Adapters older than 0.4.1 do not hand over: end them once.
- **Fixed:** an adapter now stops by itself when its MCP client exits.
- **Changed:** clearer errors. `storage_in_use` names the process that holds the game storage; `stale` says the world is probably paused.

## v0.2.0 – 2026-12-18 (mod and adapter 0.4.0)

- **New:** full terminal control. `get_block_controls` lists every terminal property and action, `set_property` sets any Boolean, number, colour or text property, and `apply_action` applies any terminal action.
- **New:** programmable block scripts with `write_program`, `write_custom_data`, `run_program` and `read_program`.
- **New:** the interface also reaches grids docked through a connector.
- **Fixed:** flickering surfaces and inside-out parts on the block, and the yellow box with corner triangles when aiming at the screen.

## v0.1.0 – 2026-12-18 (mod and adapter)

- First public release: the Ship Companion Interface block for large and small grids, and ten MCP tools to list and select ships, read status, blocks, inventories and assembler queues, switch supported lights and queue supported components.

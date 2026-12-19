# Changelog

GridMCP has two parts: the **mod** on the [Steam Workshop](https://steamcommunity.com/sharedfiles/filedetails/?id=3858456865) and the **adapter** from the [GitHub releases](https://github.com/vrankie/GridMCP/releases). Each release names the part it changes. Full release notes are in [release/](release/).

## Unreleased (mod)

In the source code, not yet in the Workshop mod.

- `get_block` reports an air vent's room oxygen level (0 to 1), its status, whether it is set to depressurize and whether the room can be pressurized.
- `get_block` reports a light's radius, intensity and falloff as the terminal shows them; falloff read 0 before.
- Writing an empty script with `write_program` reports `cleared` instead of claiming that the script compiled.
- The Ship Companion Interface costs more to build. Large grid: 8 computers and 2 superconductors; small grid: 4 computers and 1 superconductor. Large steel tubes are no longer needed.

## Unreleased (adapter 0.4.3)

- `get_ship_status` reports `adapter_version`, so an agent can tell which adapter it talks to.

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

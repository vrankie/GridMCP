# GridMCP adapter

The adapter connects your MCP client (such as Claude Code or Codex) to the **GridMCP** mod in Space Engineers 1. It runs on your own Windows PC, next to the game, and talks to the mod through files in the mod's storage folder. It needs no network connection.

## What you need

- Space Engineers 1 with the [GridMCP mod](https://steamcommunity.com/sharedfiles/filedetails/?id=3858456865), in an offline singleplayer world.
- [Python](https://www.python.org/downloads/) 3.10 or later. The adapter uses only the standard library; there is nothing else to install.
- An MCP client, such as Claude Code or Codex.

## Set up

1. **Unpack the adapter** to a fixed folder, for example `C:\Games\GridMCP-adapter`. It contains `serve.py`.
2. **Load the game once.** Add GridMCP to an offline world, load it and build a **Ship Companion Interface** that is switched **On**. The mod now creates its storage folder:

   ```text
   %APPDATA%\SpaceEngineers\Storage\3858456865.sbm_SEShipMcp
   ```

   It contains `state-a.xml` or `state-b.xml` once the game is running.
3. **Create a configuration file**, for example `C:\Games\GridMCP-adapter\gridmcp.json`, with the full path to that folder. Replace `YourName` with your Windows user name; forward slashes work fine:

   ```json
   {
     "storage_path": "C:/Users/YourName/AppData/Roaming/SpaceEngineers/Storage/3858456865.sbm_SEShipMcp"
   }
   ```

4. **Connect your MCP client** as described below.
5. **Try it:** with the world loaded, ask your agent to list your ships.

Keep the adapter and its configuration file outside the folder your agent works in, so the agent cannot change them. A separate folder for playing with your agent, holding only the MCP configuration, works well.

### Claude Code

Add the adapter to `.mcp.json` in the folder you start Claude Code from, with full paths to Python, `serve.py` and your configuration file. Approve the server when Claude Code asks. More on [MCP in Claude Code](https://code.claude.com/docs/en/mcp).

```json
{
  "mcpServers": {
    "se_ship": {
      "type": "stdio",
      "command": "C:/Path/To/python.exe",
      "args": ["-B", "C:/Games/GridMCP-adapter/serve.py", "--config", "C:/Games/GridMCP-adapter/gridmcp.json"]
    }
  }
}
```

### Codex

Add the adapter to `.codex/config.toml` in a trusted project folder, with full paths. More on [MCP in Codex](https://developers.openai.com/codex/mcp/).

```toml
[mcp_servers.se_ship]
command = 'C:\Path\To\python.exe'
args = ['-B', 'C:\Games\GridMCP-adapter\serve.py', '--config', 'C:\Games\GridMCP-adapter\gridmcp.json']
```

Codex asks before each call that can change your ship. Reads, `select_ship` and `queue_components` run without asking. To stop the questions for a tool you trust, choose to always allow it when Codex asks, or add it to the configuration:

```toml
[mcp_servers.se_ship.tools.set_property]
approval_mode = "approve"
```

`approve` runs the tool without asking, also for irreversible actions such as detonating warheads through `apply_action` or a script. Keep `apply_action` and `run_program` on asking if you are not sure.

### Optional skill

The [se-ship skill](skills/se-ship/SKILL.md) teaches the agent how to work with your ships. Copy it to `.claude/skills/se-ship/SKILL.md` for Claude Code or `.agents/skills/se-ship/SKILL.md` for Codex.

## Using it

Ask in your own words; the agent picks the right tools. It first lists the ships and stations with an interface switched **On** and selects the one you mean. Ask it to switch when you want to work on another ship.

| Tools | What they do |
| --- | --- |
| `list_ships`, `select_ship`, `get_ship_status` | List your enabled ships and stations, choose one and read its status. |
| `list_blocks`, `get_block`, `list_inventory` | Browse blocks and their inventories. |
| `get_block_controls`, `set_property`, `apply_action` | Read terminal settings with their ranges and options, change them and apply terminal actions, also actions that take a value such as `SetRadius`. |
| `read_custom_data`, `write_custom_data` | Read and replace the custom data of any terminal block. |
| `transfer_items` | Move items between inventories through the conveyor system. |
| `get_production_queue`, `list_recipes`, `queue_components`, `remove_queue_items` | Read an assembler's queue and recipes, add any recipe it can make and remove queue lines. |
| `read_program`, `write_program`, `run_program` | Read, write and run programmable block scripts. |
| `get_command_status` | Check the result of an earlier change. |

Changes happen directly in the game, and the agent gets back what the game observed. If your client asks you to approve tools, allow the ones that change your ship (`set_property`, `apply_action`, `write_program`, `write_custom_data`, `run_program`, `queue_components`, `remove_queue_items`, `transfer_items`) only if you want the agent to make changes. Scripts need **In-game scripts** enabled in the world settings; nothing else needs a programmable block. Update the GridMCP mod together with the adapter: adapter 0.5.0 needs mod 0.3.0 for `transfer_items`, `list_recipes`, `remove_queue_items`, `read_custom_data` and action parameters.

## Troubleshooting

- **The agent sees no ships, or gets `access_denied`.** Check that the world is loaded, that at least one interface is switched On, and that `storage_path` points at the folder above. Only one adapter talks to the game at a time. When you start a new MCP session, its first call takes the connection over from the previous session's adapter; this takes up to about three seconds. The previous session gets it back as soon as it is used again.
- **`storage_in_use`.** Another adapter holds the storage folder and did not hand it over. It is an adapter older than 0.4.1 or a stuck process; `holder_pid` names its process when known. Close that MCP session, or end the process in Task Manager, and try again. From 0.4.1 an adapter also stops by itself when its MCP client exits.
- **`stale`.** The game sends no new data, usually because the world is paused in the Esc menu or still loading. Resume the world and try again.
- **`no_selection`.** The agent has not chosen a ship yet; ask it to list your ships and pick one. After a pause or a switch between MCP sessions the adapter selects the last ship again by itself, as long as its interface is still On.
- **`selection_changed`.** The selection changed since the agent read it, for example after the adapter restored it. The error gives the current `interface_id` and `selection_revision`; the agent retries with those.
- **`reference_expired`.** A `cell:` block reference from an older version. Ask the agent to find the block again.
- **`parameter_required`.** The action needs a value, for example `SetRadius` with `parameters: [20]`.
- **`selection_updating`.** The game is still switching to the new ship. Try again in a moment.
- **An `unknown` result.** The change may have reached the game. Ask the agent to check the command status and the current state before trying again.
- **The adapter does not start.** Your configuration file must contain only `storage_path`, as a full path. Older versions used more settings; remove them.

## Privacy and safety

- Ship data the agent reads, such as block names and LCD text, is sent to the agent's model. Switch an interface **Off** to withdraw that grid at any time.
- The game checks every request itself: only grids with an interface switched On, and only supported actions.
- Other programs running under your Windows account can read the same storage folder.

## Stop or remove

Switch the interfaces **Off** in the game to withdraw access; the connection drops after three seconds without contact. To remove the adapter, delete its entry from your MCP configuration, the optional skill and the adapter folder.

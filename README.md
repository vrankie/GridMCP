# GridMCP

Let an AI agent on your own PC fly the terminal of your **Space Engineers 1** ships and stations. GridMCP adds the **Ship Companion Interface**, a block that gives an agent such as Claude Code or Codex the same control as the terminal and a programmable block: it can read the state of your ship, change block settings, trigger actions and write and run in-game scripts for you.

Everything stays on your computer. The agent talks to a small local adapter through the Model Context Protocol (MCP); there is no network connection, no server and no account.

![Ship Companion Interface](assets/ShipCompanionInterface/renders/SEShipMcpLarge_front3q.png)

## What you can ask

- “Which blocks are damaged, and which are still under construction?”
- “Show the main assembler's queue and what it is building right now.”
- “Turn on the hangar lights and check that they are on.”
- “Open the hangar doors and set the thrusters on the docking arm to 30 % override.”
- “Write a script for the programmable block that closes all airlock doors when pressure drops, and start it.”
- “Add 20 steel plates to the assembler queue and check whether production starts.”
- “Move 500 kg of iron ingots from the cargo bay to the refinery container.”

## What you need

- Space Engineers 1 on Windows, in an **offline singleplayer** world. In multiplayer and on dedicated servers the interface stays offline.
- **In-game scripts** enabled in the world settings, if you want the agent to write scripts.
- Python 3.10 or later.
- An MCP client, such as [Claude Code](https://code.claude.com/) or [Codex](https://developers.openai.com/codex/).

## Get started

1. Subscribe to [GridMCP on the Steam Workshop](https://steamcommunity.com/sharedfiles/filedetails/?id=3858456865), add it to an offline world and load the world.
2. Build a **Ship Companion Interface** (large or small grid) on each ship or station the agent may use. Aim at its screen and press **K** to open its control panel, and switch it **On**.
3. Download the adapter from the [latest release](https://github.com/vrankie/GridMCP/releases/latest), unpack it and follow its README to connect your MCP client.
4. Ask your agent to list your ships, pick one and start asking questions.

Want a companion with its own name and character on board? The [companion folder](companion/README.md) is a ready-made project for Claude Code or Codex with a setup wizard.

## The block

- An airtight full cube for large and small grids that mounts on every face, with paintable armour panels. The screen and status lights follow the block's working state.
- The **On/Off** switch is your access control. On: the agent may use this grid. Off: the grid disappears from the agent's list and further calls stop.
- One grid can carry several interfaces; it is listed once and stays available while any of them is On.
- Like a programmable block, the interface reaches its own grid, subgrids on rotors, hinges and pistons, and grids docked through connectors.

## What the agent can do

- List the ships and stations with an interface switched On, and switch between them.
- Read the ship status: block counts, damaged and unfinished blocks, batteries, motion and gravity.
- Browse blocks and inspect a block, its inventory, its custom data, air vent pressure and assembler queues.
- Read and set terminal properties (on/off, ranges, overrides, colours, LCD text …) with their ranges and options, and apply terminal actions (open doors, trigger timers, lock connectors, set a radius or colour …).
- Move items between containers through the conveyor system.
- Add any recipe an assembler can make to its queue, including modded ones, and remove queue lines again.
- Write a script into a programmable block, set its custom data and run it with an argument. The agent sees whether it compiled and the script's Echo output; compiler messages are shown in the in-game editor.

None of this needs a programmable block on the grid. Every action runs in the game and reports what the game actually observed.

## Good to know

- Ship data the agent reads, such as block names and LCD text, is sent to the agent's model. Switch an interface Off to withdraw that grid at any time.
- The mod's script runs only in offline singleplayer and writes only to its own storage folder.

## Help and source

What changed in each version is in the [changelog](CHANGELOG.md). Found a bug or have an idea? Open an [issue](https://github.com/vrankie/GridMCP/issues). Want to build the mod yourself? See the [developer documentation](docs/ontwikkeling.md).

Licensed under the [GNU General Public License v3.0](LICENSE). This is an unofficial, non-commercial fan project for [Space Engineers](https://store.steampowered.com/app/244850/Space_Engineers/); it is not affiliated with or endorsed by Keen Software House.

# Ship integration feasibility study

The [companion design](ontwerp.md) records current decisions. This note explains what the first transport experiment must establish.

## Documented interfaces

| Mechanism | Documented purpose | Question for the experiment |
| --- | --- | --- |
| `MyAPIGateway.Entities` and typed block interfaces | Read game data within one instance | Does the approved selection match the player's ship? |
| `MyAPIGateway.Utilities` local or world storage | Read and write game-managed files | Can a separate process reliably exchange records during play, after restart and with a subscribed build? |
| `Utilities.SendModMessage` | Communicate between mods in the same game instance | Relevant only for another in-game component. |
| `MyAPIGateway.Multiplayer` | Exchange messages between game clients and server | Outside the singleplayer scope. |
| External MCP server | Communicate with the agent client over stdio | How can it communicate with the mod? Stdio covers only the client-to-server connection. |

[Keen ModAPI gateway](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/Sandbox.ModAPI.MyAPIGateway.html) · [Keen Utilities](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/VRage.Game.ModAPI.IMyUtilities.html) · [Keen Multiplayer](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/VRage.Game.ModAPI.IMyMultiplayer.html) · [MCP architecture](https://modelcontextprotocol.io/docs/learn/architecture)

Use only approved ModAPI features. Do not rely on arbitrary paths, HTTP listeners or sockets inside the game. A game plugin has different installation and distribution rules and is outside this design. [Whitelist](https://spaceengineers.wiki.gg/wiki/Modding/Reference/Programming/Whitelist) · [Keen plugin policy](https://www.spaceengineersgame.com/plugins/)

## First experiment

1. Select one ship explicitly in an offline PC test world. A known cockpit can identify the initial test grid. Use the actual grid ID after selection.
2. Write a small versioned record using game-managed storage. Include grid ID, display name, sample time, position, velocity and optionally natural gravity. Specify units and world coordinates. Serialize large IDs as decimal strings to avoid precision loss.
3. Read the snapshot from a separate local process. Test concurrent reads and writes, paused simulation, shutdown and restart. Include a monotonic sequence. Reject partial data and mark the last valid snapshot stale. Measure wall-clock latency and simulation impact before committing to this transport.
4. Expose `get_ship_status` through a local MCP server. Verify freshness, offline status, removed grids and parse failures in both clients. Storage belongs to the game process that runs the mod.

## Separate write experiment

Use the enabled interface to change one reviewed test lamp. Check ship selection, player block access and limits immediately before execution. Verify the resulting value inside the game. Record behavior when switching ships, turning the interface Off, expiring transport, or changing grid topology. Document installation steps and the permitted distribution channel.

The storage path, latency budget, compatibility across game updates and ability to restrict access to a single ship remain experimental. If the experiment fails, keep the in-game status panel and revisit the transport within the permitted API.

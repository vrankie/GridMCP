# SE Ship MCP

A shipboard companion prototype for **Space Engineers 1** on Windows, targeting local offline singleplayer. Build a Ship Companion Interface on each ship or station the agent should be able to use. The block is an airtight full cube with its own model ([source](assets/ShipCompanionInterface/README.md)); aim at its screen and press F to open the terminal. Its native On/Off switch controls access.

The [mod source](mod/) contains the small- and large-grid interface blocks, terminal controls and ship operations. The [adapter source](server/) is staged separately in this checkout for integration testing. It uses Python 3.10+ and MCP over stdio. This is an unpublished development build. It will be published on the Steam Workshop as **GridMCP**.

## Example requests

- “Which blocks are damaged, and which are still under construction?”
- “Show the main assembler's queue and current activity.”
- “Turn on these hangar lights and verify their state.”
- “Add 20 steel plates to the assembler queue and check whether production starts.”

The game simulates production. A queue observation and delivered components are tracked separately. Cargo writes are gated on Survival validation of the conveyor checks. Native GPS assignment is absent pending public API validation.

## Run the development build

1. Follow the [local test instructions](docs/lokale-test.md) to load the mod in a separate offline world.
2. Leave the interface **On** for each ship or station the agent should be able to inspect and operate. Configure the adapter's local storage path once. [Configure Codex or Claude Code](server/README.md)
3. Use `list_ships` and `select_ship` to choose or switch to an enabled interface. Use `get_ship_status` to verify the active ship and data freshness. Ship data returned to your agent may enter its model context.
4. Supported changes run directly on the selected ship. Turn the interface **Off** to remove it from the catalog and stop further ship calls.

## Run automated checks

```powershell
./tools/Test-ModBuild.ps1
./tools/Test-ModAssets.ps1
python -B -m unittest discover -s server/tests -v
python -B tools/test_wire.py
```

## Publish on the Steam Workshop

GridMCP is on the [Steam Workshop](https://steamcommunity.com/sharedfiles/filedetails/?id=3858456865). It is published from the game as the local mod **GridMCP**. Build and check the upload folder with `./tools/Build-WorkshopMod.ps1`. Players get the adapter from the GitHub release, packed with `./tools/Build-AdapterRelease.ps1 -Version <vX.Y.Z>`; see the [publishing checklist](workshop/PUBLISHING.md) for the thumbnail, description, tags and `modinfo.sbmi`.

## Documentation

- [Companion design and acceptance tests](docs/ontwerp.md)
- [Ship systems](docs/spel-en-systemen.md)
- [Building and testing a mod](docs/mod-bouwen-en-testen.md)
- [ModAPI reference](docs/modapi.md)
- [Transport feasibility study](docs/scheepsintegratie.md)
- [Wire protocol](server/PROTOCOL.md)

Licensed under the [GNU General Public License v3.0](LICENSE). This is an unofficial, non-commercial project for [Space Engineers](https://store.steampowered.com/app/244850/Space_Engineers/) by Keen Software House. The development build targets game version [1.211.019](https://www.spaceengineersgame.com/space-engineers-hotfix-1-211-019/).

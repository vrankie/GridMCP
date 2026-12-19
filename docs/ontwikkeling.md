# Developer documentation

This page is for working on GridMCP itself. Players start at the [README](../README.md).

The [mod source](../mod/) contains the small- and large-grid interface blocks, terminal controls and ship operations. The [adapter source](../server/) is the local MCP server (Python 3.10+, standard library only, MCP over stdio). The block model is built from [its Blender source](../assets/ShipCompanionInterface/README.md). The development build targets game version [1.211.019](https://www.spaceengineersgame.com/space-engineers-hotfix-1-211-019/).

## Run the development build

1. Follow the [local test instructions](lokale-test.md) to load the mod as `SEShipMcpDev` in a separate offline world.
2. Point the adapter's `storage_path` at `%APPDATA%\SpaceEngineers\Storage\SEShipMcpDev_SEShipMcp` and [configure an MCP client](../server/README.md).
3. Use `list_ships`, `select_ship` and `get_ship_status` to choose and verify the active ship.

## Run automated checks

```powershell
./tools/Test-ModBuild.ps1
./tools/Test-ModAssets.ps1
python -B -m unittest discover -s server/tests -v
python -B tools/test_wire.py
python -B -m unittest companion/test_setup.py
```

The adapter tests use temporary files. To run 1,000 simulated file exchanges, set `SESHIP_TRANSPORT_BENCHMARK=1` and run the same unittest command. The fixture tests cover protocol negotiation, discovery, parsing, world connection, selection, revocation and ambiguous writes; the in-game storage path, whitelist, round trip and client integration need a live run (`tools/test_live.py`). The adapter accepts MCP versions 2024-11-05, 2025-03-26, 2025-06-18 and 2025-11-25; mod and adapter must both support [file transport v3](../server/PROTOCOL.md).

## Release

The mod is published on the [Steam Workshop](https://steamcommunity.com/sharedfiles/filedetails/?id=3858456865) from the game as the local mod **GridMCP**; build the upload folder with `./tools/Build-WorkshopMod.ps1`. The adapter is attached to a GitHub release, packed with `./tools/Build-AdapterRelease.ps1 -Version <vX.Y.Z>`. Its zip contains `server/`, so `server/README.md` is the player's setup guide. See the [publishing checklist](../workshop/PUBLISHING.md) for the thumbnail, description, tags and `modinfo.sbmi`.

## Further reading

- [Companion design and acceptance tests](ontwerp.md)
- [Ship systems](spel-en-systemen.md)
- [Building and testing a mod](mod-bouwen-en-testen.md)
- [ModAPI reference](modapi.md)
- [Transport feasibility study](scheepsintegratie.md)
- [Wire protocol](../server/PROTOCOL.md)

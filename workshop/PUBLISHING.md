# Publishing GridMCP

GridMCP is published from the game, as a local mod in `%APPDATA%\SpaceEngineers\Mods\GridMCP`. Sources: Keen's [Workshop guide](https://www.spaceengineersgame.com/modding-guides/space-engineers-workshop-guide/), the wiki's [Creating and uploading mods](https://spaceengineers.wiki.gg/wiki/Modding/Tutorials/Creating_And_Uploading_Mods) and the [Official Mod Policy](https://spaceengineers.wiki.gg/wiki/Modding/Official_Mod_Policy).

## Files in this folder

| File | Purpose |
| --- | --- |
| `thumb.jpg` | Workshop and mod.io preview, 1280 × 720, under 1 MB. Made with `tools/blender/make_thumbnail.py`. |
| `description.bbcode` | Workshop description in Steam BBCode. Paste it on the Workshop page after the first publish. |
| `modinfo.sbmi` | Backup of the Workshop IDs: Steam item [3858456865](https://steamcommunity.com/sharedfiles/filedetails/?id=3858456865). |

## Before publishing

1. Players get the adapter (`server/`) from the GitHub release; `description.bbcode` links to https://github.com/vrankie/GridMCP/releases/latest. For a new adapter version run `./tools/Build-AdapterRelease.ps1 -Version <vX.Y.Z>` and attach the zip to a new release.
2. Run the checks from the [developer documentation](../docs/ontwikkeling.md#run-automated-checks) and build the upload folder:

   ```powershell
   ./tools/Build-WorkshopMod.ps1
   ```

   This builds `dist/GridMCP` with `Data`, `Models`, `Textures` and `thumb.jpg`. The script fails on any other file type and on a thumbnail over 1 MB or under 512 × 288.
3. Close the game and install the build as the local mod `GridMCP` from your own PowerShell:

   ```powershell
   ./tools/Build-WorkshopMod.ps1 -Install
   ```

4. Test it once more as `GridMCP` in an offline world: block in the G menu, icon, K on the screen, On/Off, catalog via `tools/test_live.py`. The storage folder of this local copy differs from the test mod's, so point the adapter's `storage_path` at the folder that contains `state-a.xml` after loading.

## Publish

1. Start the game, choose **Load Game**, select a world and open **Edit Settings › Mods**. Do not load the world.
2. Select **GridMCP** (the house icon marks local mods) and press **Publish**.
3. Choose the tags **Block** and **Script**, and the destination: Steam, and mod.io if you also want it there.
4. Publish first as **Hidden** or **Unlisted**. Subscribe with Steam, load an offline world with the subscribed copy only and repeat the check from step 4 above. The subscribed copy uses its own storage folder; look for the folder under `%APPDATA%\SpaceEngineers\Storage` that contains `state-a.xml`.
5. On the Workshop page: set the title to **GridMCP**, paste `description.bbcode`, add screenshots (`assets/ShipCompanionInterface/renders/`), then make the item **Public**.

## After the first publish

The game writes `modinfo.sbmi` into `%APPDATA%\SpaceEngineers\Mods\GridMCP`. It holds the Workshop IDs and is required to update the same item; without it, **Publish** creates a new item. The backup in this folder follows the wiki's template for [manually creating the modinfo.sbmi](https://spaceengineers.wiki.gg/wiki/Modding/Tutorials/Creating_And_Uploading_Mods): it keeps only the Workshop IDs and leaves out the game's `SteamIDOwner`, so the public repository does not expose the owner's Steam ID. `Build-WorkshopMod.ps1 -Install` restores it from here when the local copy is missing. If you also publish to mod.io, add a second `<WorkshopId>` with `<ServiceName>mod.io</ServiceName>`.

## Policy notes

- No DLC assets: all materials, the construction stages (vanilla battery) and the icons come from the base game or this project, so no `<DLC>` tag is needed.
- No plugins, DLLs or executables: the upload contains only `.sbc`, `.cs`, `.mwm`, `.dds` and `thumb.jpg`.
- The script runs only in offline singleplayer and writes only to its own local storage.

# Building and testing a Space Engineers mod

## Choose the appropriate format

| Format | Purpose | Constraints |
| --- | --- | --- |
| `.sbc` definitions | Blocks, recipes, items and prefabs | Fields and override support vary by definition type. |
| C# ModAPI mod | World and block logic, terminal controls, events and telemetry | The game compiles source under a whitelist. Combine with definitions and assets as needed. |
| Programmable Block | In-game automation using `MyGridProgram`, `Main`, `GridTerminalSystem` and optional `Storage` | Separate Ingame API, instruction budget and `EnableIngameScripts` setting |
| Scenario or blueprint | Playable world, mission or build | Each has its own distribution category. |
| External application | Separately managed companion | Never package plugins in the Workshop item. |

[Keen modding guide](https://www.spaceengineersgame.com/modding-guides/modding/) · [C# introduction](https://spaceengineers.wiki.gg/wiki/Modding/Reference/Programming/Intro) · [Programmable Block scripts](https://spaceengineers.wiki.gg/wiki/Scripting/The_Anatomy_of_a_Script) · [Keen plugin policy](https://www.spaceengineersgame.com/plugins/)

## Windows load test

1. Open Space Engineers local files in Steam. Record the build and installation path. Use `Content\Data` as a reference for definitions and `Bin64` for permitted assembly references.
2. Keep the mod source in the repository. Deploy the layout below to `%APPDATA%\SpaceEngineers\Mods\SEShipProbe` using a copy, local junction or permitted development tooling. A data-only mod needs only its definitions under Data.
3. Create a separate offline Creative world or copy an existing save. Activate the local mod under **Load Game → Edit Settings → Mods**. Reload after changes. Since 1.206, ordinary mods generally work without Experimental Mode. Check the actual world settings. Ingame Scripts is a separate setting for Programmable Blocks.
4. Look for a single startup marker in `%APPDATA%\SpaceEngineers\SpaceEngineers_*.log`. Check nearby compilation, definition and loading errors against what actually happens in the world.
5. Test a clean start and an existing save. Restart the game after a crash or failed return to the menu to rule out leftover hooks.

[Development environment](https://spaceengineers.wiki.gg/wiki/Modding/Tutorials/Setting_Up_a_Modding_Environment) · [Creating and uploading local mods](https://spaceengineers.wiki.gg/wiki/Modding/Tutorials/Creating_And_Uploading_Mods) · [Experimental Mode](https://spaceengineers.wiki.gg/wiki/Experimental_mode) · [Logs](https://spaceengineers.wiki.gg/wiki/Support) · [Troubleshooting](https://spaceengineers.wiki.gg/wiki/Modding/Troubleshooting)

```text
SEShipProbe/
  Data/
    Scripts/
      SEShipProbe/
        LoadProbe.cs
    MyDefinitions.sbc    # optional
  Models/                # optional
  Textures/              # optional
```

The first folder under `Data\Scripts` groups source files into an assembly and affects storage naming. Use one stable compilation folder. Compile the probe against the target game assemblies, then verify game loading, whitelist compatibility and log output in the game. [Programming introduction](https://spaceengineers.wiki.gg/wiki/Modding/Reference/Programming/Intro) · [Session component](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/VRage.Game.Components.MySessionComponentBase.html)

```csharp
using VRage.Game.Components;
using VRage.Utils;

namespace SEShipProbe
{
    [MySessionComponentDescriptor(MyUpdateOrder.NoUpdate)]
    public sealed class LoadProbe : MySessionComponentBase
    {
        public override void BeforeStart()
        {
            MyLog.Default.WriteLineAndConsole("[SEShipProbe] World loaded");
        }
    }
}
```

## Development environment and assets

Follow the [publication review](ontwerp.md#publication-review) for permitted tools.

- **C#** — MDK² and MDK Hub document project references, analysers and deployment for editors such as Visual Studio, Rider and VS Code. Check the Mod template, Bin64 path, language version and SDK against the target runtime. Always verify compilation in the game. [MDK²](https://malforge.github.io/spaceengineers/mdk2/) · [MDK Hub setup](https://malforge.github.io/spaceengineers/mdk2/Getting-Started-with-MDK-Hub.html) · [Whitelist](https://spaceengineers.wiki.gg/wiki/Modding/Reference/Programming/Whitelist)
- **SBC** — Find the corresponding definition type in the installed game data. Put XML under Data. Use a unique TypeId/SubtypeId pair with a project prefix. For intentional overrides check support, existing IDs and mod load order. Renaming a file cannot resolve duplicate IDs. [Game files](https://www.spaceengineersgame.com/modding-guides/modding/) · [SBC reference](https://spaceengineers.wiki.gg/wiki/Modding/Reference) · [Mod conflicts](https://spaceengineers.wiki.gg/wiki/Mods)
- **Block models** — Start with the Space Engineers Mod SDK. Review export requirements for `.mwm` assets. Check scale, collision, mount points, textures, icons, construction stages, ports and mirroring. Check definition paths. For a functional prototype use an existing permitted model reference where possible. [Official tools](https://spaceengineers.wiki.gg/wiki/Modding/OfficialTools) · [SEUT reference](https://spaceengineers.wiki.gg/wiki/Modding/Tools/SEUT) · [Example block workflow](https://spaceengineers.wiki.gg/wiki/Modding/Tutorials/Recipes/Armor_Block)

## Test matrix

| Scenario | Check |
| --- | --- |
| Offline Creative, enabled and disabled | One initialization per load. No feature in a clean world without the mod. |
| Creative and Survival, both grid sizes | Account for unfinished blocks, damage, power, fuel and components. |
| Station, ship, space and planet | Verify reference frames, motion and power measurements. |
| Connector, rotor, merge and split | Verify membership, invalidation and no duplicate counts. |
| Save, reload and world switch | Restore intended data only. Handle removed grids and older storage formats. |
| Listen and dedicated hosts if ever supported | Test authority, access, synchronization, reconnect, late join and absence of a local player. |
| Many grids and blocks | Limit scans and logging. Compare simulation speed and errors with the feature disabled. |

Record build, platform, world settings, active mods and order, steps, expected and actual results and relevant logs. Back up saves before testing removal of a custom block mod. [Troubleshooting](https://spaceengineers.wiki.gg/wiki/Modding/Troubleshooting) · [World settings](https://spaceengineers.wiki.gg/wiki/Mods)

## Packaging and publishing

Keep Data directly under the mod root. Include required assets and C# source. Exclude IDE assemblies, temporary files, external software and logs. After completing the release checks, use **Publish** from the local mod list for the designated service. Test the subscribed version in a clean world with declared dependencies. Record world settings, version requirements, Workshop ID, update steps and DLC. Console support would require separate testing, especially for client-side C#.

[Publishing workflow](https://spaceengineers.wiki.gg/wiki/Modding/Tutorials/Creating_And_Uploading_Mods) · [Workshop](https://spaceengineers.wiki.gg/wiki/Workshop) · [Mod policy](https://spaceengineers.wiki.gg/wiki/Modding/Official_Mod_Policy) · [Platform differences](https://spaceengineers.wiki.gg/wiki/Mods)

# ModAPI reference

## Sources in priority order

1. Check namespace, assembly, signature and inherited members in Keen's public API. Consult community documentation and the whitelist for gaps. [Keen API](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/index.html) · [Community API](https://malforge.github.io/spaceengineers/modapi/) · [Whitelist](https://spaceengineers.wiki.gg/wiki/Modding/Reference/Programming/Whitelist)
2. Verify against the target installation, definitions and game compiler. Check maintained examples for lifecycle conventions. [Development environment](https://spaceengineers.wiki.gg/wiki/Modding/Tutorials/Setting_Up_a_Modding_Environment) · [THDigi examples](https://github.com/THDigi/SE-ModScript-Examples)
3. Treat archived source as historical context only. [Historical archive](https://github.com/KeenSoftwareHouse/SpaceEngineers)

## Entry points and lifecycle

| Purpose | Interface |
| --- | --- |
| One component per loaded world | `MySessionComponentBase` with `MySessionComponentDescriptor` and appropriate `MyUpdateOrder`. Use NoUpdate for event-only components. |
| Per-block behaviour | `MyGameLogicComponent` and `MyEntityComponentDescriptor` filtered by custom subtype. Check scene and grid readiness. |
| Game services | `Sandbox.ModAPI.MyAPIGateway` exposes Session, Entities, GridGroups, Players, Multiplayer, Utilities, Physics and TerminalControls. Wait until each required service is available. |

Use LoadData for early initialization and BeforeStart or a later callback for world-dependent work. Register handlers once. Save persistent data in Save. Unregister handlers, clear caches and stop deferred work in UnloadData. Remove block registrations on closure or removal. [Session component](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/VRage.Game.Components.MySessionComponentBase.html) · [Game logic](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/VRage.Game.Components.MyGameLogicComponent.html) · [Entity descriptor](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/VRage.Game.Components.MyEntityComponentDescriptor.html) · [Gateway](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/Sandbox.ModAPI.MyAPIGateway.html)

## Interfaces by task

| Task | Starting point |
| --- | --- |
| Find a grid or entity | `MyAPIGateway.Entities`, `VRage.ModAPI.IMyEntity` and `VRage.Game.ModAPI.IMyCubeGrid`. Prefer a known ID or targeted lookup. |
| Inventory construction state | `IMyCubeGrid.GetBlocks` and `IMySlimBlock`. Armour can lack a FatBlock. Cast only where supported. |
| Define ship scope | `IMyCubeGrid.GetGridGroup` or `MyAPIGateway.GridGroups` with the appropriate `GridLinkTypeEnum`. Test mechanical and electrical membership. |
| Position, speed, orientation and mass | `IMyEntity.WorldMatrix` and `Sandbox.ModAPI.IMyShipController` including GetShipVelocities(), CalculateShipMass(), GetNaturalGravity() and GetArtificialGravity(). Specify reference and mass field. |
| Flight observations | Read controller and propulsion status where supported. Never expose direct control. Validate native AI settings independently. |
| Terminal and permissions | `IMyTerminalBlock`, `IMyFunctionalBlock` and `MyAPIGateway.TerminalControls`. Recheck access where each operation runs. |
| Cargo, production and reserves | `IMyInventory`, `IMyBatteryBlock`, `IMyGasTank` and `IMyAssembler`. Verify inventory indices, definitions and units. |
| Changes | Track entity and grid events including OnGridSplit and OnGridMerge. Combine with bounded rescans. |

[Grid events](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/VRage.Game.ModAPI.IMyCubeGrid.html) · [Grid links](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/VRage.Game.ModAPI.GridLinkTypeEnum.html) · [Ship controller](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/Sandbox.ModAPI.IMyShipController.html) · [Terminal block](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/Sandbox.ModAPI.IMyTerminalBlock.html) · [Block interfaces](https://spaceengineers.wiki.gg/wiki/Scripting/Controlling_Things)

Use the task's ModAPI interface. Members may be inherited from Ingame interfaces. Alias a specific Ingame type when required to avoid ambiguous imports. [Programming introduction](https://spaceengineers.wiki.gg/wiki/Modding/Reference/Programming/Intro)

## Multiplayer and storage

- **Authority** — Multiplayer is outside the companion's current scope. In a multiplayer mod the server decides world changes, shared settings and grid actions. Keep HUD and input client-side. A dedicated server has no local player UI. A listen host can be both player and server. [Dedicated servers](https://www.spaceengineersgame.com/dedicated-servers/) · [Multiplayer API](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/VRage.Game.ModAPI.IMyMultiplayer.html)
- **Messages** — RegisterSecureMessageHandler and SendMessageToServer support client/server traffic. Use the callback sender, validate size and version, and check specific access on the server. Keep account, identity and entity IDs separate. Supply an initial snapshot to late joiners. Unregister the same delegate. SendModMessage is for mods within one game instance. [Multiplayer API](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/VRage.Game.ModAPI.IMyMultiplayer.html) · [Utilities API](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/VRage.Game.ModAPI.IMyUtilities.html)
- **Storage** — Use world storage for save-specific data and local storage for installation-specific data. Test MyModStorageComponent with a registered entity key across copies, blueprints, merges and splits. Version records and load safe defaults. CustomData is editable by players and scripts. Never store authorization there. [Saving and synchronization](https://spaceengineers.wiki.gg/wiki/Modding/Reference/Save_and_Sync) · [Utilities API](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/VRage.Game.ModAPI.IMyUtilities.html)
- **Performance** — Bound work per update. Avoid world scans and log entries every tick. Reuse collections and invalidate caches on topology changes. Treat game objects as game-thread-bound unless explicitly documented otherwise. Use Utilities.InvokeOnGameThread for verified callbacks where required. Measure elapsed time and simulation speed separately. [Session example](https://github.com/THDigi/SE-ModScript-Examples/blob/master/Data/Scripts/Examples/BasicExample_GameLogicAndSession/Session.cs) · [Utilities API](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/VRage.Game.ModAPI.IMyUtilities.html)

# Ship systems

Space Engineers is a 3D sandbox by Keen Software House. Players build ships, rovers and stations, process materials, repair structures and explore deformable planets and asteroids. Creative supports rapid construction and pasting. Survival requires resources for construction, production and life support. Worlds can run locally, on a listen host or on a dedicated server. A blueprint stores a design for pasting or projection. [Game overview](https://www.spaceengineersgame.com/features/) · [Dedicated servers](https://www.spaceengineersgame.com/dedicated-servers/)

## Grids, blocks and connections

| Concept | Implications for a mod |
| --- | --- |
| Grid | An entity with its own position, orientation and cell coordinates. Small and large grids have different scales. |
| Block | One block may occupy multiple cells and may have no terminal. |
| Subgrid | Rotors, hinges, pistons and wheel suspensions can link separate grids mechanically. |
| Connector | Joins grids without merging them. Docking may share resources across a ship boundary. |
| Merge block | Can combine compatible grids into one grid. Recheck identity and scope. |
| Landing gear or magnetic plate | Physical attachment alone grants no access. |

[Grids and subgrids](https://spaceengineers.wiki.gg/wiki/Grid) · [Connectors](https://spaceengineers.wiki.gg/wiki/Connector) · [Merge blocks](https://spaceengineers.wiki.gg/wiki/Merge_Block) · [Grid API links](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/VRage.Game.ModAPI.GridLinkTypeEnum.html)

Define the ship boundary explicitly for each operation. Names can change. IDs refer to current entities whose composition and lifetime can change on split or merge. Test a rotor, connector and merge block. [Grid API](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/VRage.Game.ModAPI.IMyCubeGrid.html) · [Grid relations](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/VRage.Game.ModAPI.GridLinkTypeEnum.html)

## Onboard systems

| System | Behaviour and edge cases |
| --- | --- |
| Control | Cockpits and remote controls provide control references. Select one explicitly and track changes in player control. |
| Translation and rotation | Thrusters act along their axes. Gyroscopes rotate the ship. Dampeners use available thrust. Existing overrides can conflict with native controls. |
| Gravity and atmosphere | Natural gravity affects mobile grids. Artificial gravity affects susceptible objects including artificial mass. Thruster performance may depend on atmosphere. A controller measurement differs from whole-ship acceleration. |
| Electricity | Batteries, reactors, engines, solar panels and turbines supply connected loads. Distinguish demand, actual supply, capacity and stored energy. |
| Hydrogen and oxygen | Generators process ice. Tanks store gas. Hydrogen thrusters require fuel and electricity. Airtightness and air supply are separate requirements. Block orientation and doors can affect pressurization. |
| Cargo and production | Transfers depend on powered conveyors, port size, sorters, settings and filters. Refineries process ore into ingots. Assemblers use production blueprints. Item IDs differ from blueprint IDs. |
| Construction and damage | Welding consumes components. Damage can disable or remove a block or split a grid. Count multi-cell blocks once. |
| Players, AI and access | Timers, event controllers, remote controls and AI blocks can trigger actions. Ownership, sharing, factions and world settings affect access. |

[Control stations](https://spaceengineers.wiki.gg/wiki/Control_Station) · [Thrusters](https://spaceengineers.wiki.gg/wiki/Thruster_mechanics) · [Gravity](https://spaceengineers.wiki.gg/wiki/Gravity) · [Building and power](https://spaceengineers.wiki.gg/wiki/How_to_build) · [Conveyors](https://spaceengineers.wiki.gg/wiki/Conveyor_system) · [Airtightness](https://spaceengineers.wiki.gg/wiki/Pressurization) · [Block control](https://spaceengineers.wiki.gg/wiki/Scripting/Controlling_Things) · [World settings](https://spaceengineers.wiki.gg/wiki/Modding/Reference/Saves/SessionSettings)

## Interpreting measurements

Specify the quantity, timestamp, unit, reference frame and included grids. Report world position in metres, linear velocity in m/s, controller orientation and fill fractions with explicit percentage conversions. Distinguish total speed from forward speed and MW from MWh. Weight tank and battery totals by capacity. Distinguish missing and disabled equipment. [Controller API](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/Sandbox.ModAPI.Ingame.IMyShipController.html) · [Grid API](https://keensoftwarehouse.github.io/SpaceEngineersModAPI/api/VRage.Game.ModAPI.IMyCubeGrid.html)

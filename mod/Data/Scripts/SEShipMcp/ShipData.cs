using System;
using System.Collections.Generic;
using System.Globalization;
using Sandbox.ModAPI;
using VRage.Game.ModAPI;
using VRageMath;

namespace SEShipMcp
{
    internal sealed partial class ShipData
    {
        // Reported by get_ship_status so a client can tell which mod build the game runs.
        internal const string ModVersion = "0.3.0";
        private const int MaxBlocks = 25000;
        private const int MaxCursors = 12;
        private const int IndexBudget = 500;
        private static readonly CultureInfo Culture = CultureInfo.InvariantCulture;
        private readonly List<IMyCubeGrid> watched = new List<IMyCubeGrid>();
        private readonly List<IMySlimBlock> scan = new List<IMySlimBlock>();
        // The live index keeps answering while block changes are folded into a replacement index.
        private List<BlockEntry> blocks = new List<BlockEntry>();
        private Dictionary<string, BlockEntry> byId = new Dictionary<string, BlockEntry>(StringComparer.Ordinal);
        private List<BlockEntry> nextBlocks = new List<BlockEntry>();
        private Dictionary<string, BlockEntry> nextById = new Dictionary<string, BlockEntry>(StringComparer.Ordinal);
        private readonly Dictionary<string, PageCursor> cursors = new Dictionary<string, PageCursor>(StringComparer.Ordinal);
        private readonly Queue<string> cursorOrder = new Queue<string>();
        private int scanGrid;
        private int scanIndex;
        private bool indexed;
        private bool building;
        private bool tooLarge;
        private bool dirty;
        private long lastPanelTick = -60;
        private string panel = "Surveying the selected grids.";

        private sealed class BlockEntry
        {
            public string Id;
            public IMySlimBlock Slim;
            public IMyCubeGrid Grid;
            public Vector3I Cell;
        }

        private sealed class PageCursor
        {
            public string Kind;
            public string Query;
            public int Offset;
            public List<string> Ids;
        }

        public void Reset()
        {
            foreach (var grid in watched)
            {
                grid.OnBlockAdded -= Invalidate;
                grid.OnBlockRemoved -= Invalidate;
            }
            watched.Clear();
            ClearIndex();
            ClearUploads();
        }

        public void ClearCursors()
        {
            cursors.Clear();
            cursorOrder.Clear();
        }

        private void ClearIndex()
        {
            ClearLiveIndex();
            ClearNextIndex();
            scanGrid = 0;
            scanIndex = 0;
            building = false;
            tooLarge = false;
            dirty = false;
            panel = "Surveying the selected grids.";
        }

        private void ClearLiveIndex()
        {
            blocks.Clear();
            byId.Clear();
            cursors.Clear();
            cursorOrder.Clear();
            indexed = false;
            lastPanelTick = -60;
        }

        private void ClearNextIndex()
        {
            scan.Clear();
            nextBlocks.Clear();
            nextById.Clear();
        }

        private void StartIndex()
        {
            ClearNextIndex();
            scanGrid = 0;
            scanIndex = 0;
            building = true;
            dirty = false;
        }

        private void PublishIndex()
        {
            nextBlocks.Sort((a, b) => string.CompareOrdinal(a.Id, b.Id));
            var oldBlocks = blocks;
            var oldById = byId;
            blocks = nextBlocks;
            byId = nextById;
            nextBlocks = oldBlocks;
            nextById = oldById;
            ClearNextIndex();
            indexed = true;
            building = false;
            tooLarge = false;
            lastPanelTick = -60;
        }

        // A block without an entity (armour and other cube-only blocks) is named by its grid and cell. The
        // reference stays valid across index rebuilds, reselections and adapter switches while the grid exists.
        private static string CellId(IMyCubeGrid grid, Vector3I cell)
        {
            return string.Format(Culture, "cell:{0}:{1}:{2}:{3}", grid.EntityId, cell.X, cell.Y, cell.Z);
        }

        private void Invalidate(IMySlimBlock block)
        {
            dirty = true;
        }

        public void Advance(ShipScope scope)
        {
            bool same = watched.Count == scope.Grids.Count;
            for (int i = 0; same && i < watched.Count; i++)
                same = ReferenceEquals(watched[i], scope.Grids[i]);
            if (!same)
            {
                Reset();
                foreach (var grid in scope.Grids)
                {
                    watched.Add(grid);
                    grid.OnBlockAdded += Invalidate;
                    grid.OnBlockRemoved += Invalidate;
                }
            }
            // A rebuild that started before a change finishes first; the change triggers the next one.
            if (!building && (dirty || !indexed && !tooLarge))
                StartIndex();
            if (building)
                IndexChunk();
        }

        private void IndexChunk()
        {
            int budget = IndexBudget;
            while (budget > 0)
            {
                if (scanIndex >= scan.Count)
                {
                    if (scanGrid >= watched.Count)
                    {
                        PublishIndex();
                        return;
                    }
                    var grid = watched[scanGrid++];
                    scan.Clear();
                    scanIndex = 0;
                    grid.GetBlocks(scan);
                    if (scan.Count > MaxBlocks - nextBlocks.Count)
                    {
                        ClearLiveIndex();
                        ClearNextIndex();
                        building = false;
                        tooLarge = true;
                        panel = "Selection exceeds the inspection limit.";
                        return;
                    }
                    budget--;
                    continue;
                }

                var slim = scan[scanIndex++];
                budget--;
                if (slim == null || slim.CubeGrid == null || slim.IsDestroyed)
                    continue;
                var gridOfBlock = slim.CubeGrid;
                var cell = slim.Position;
                var fat = slim.FatBlock;
                bool byEntity = fat != null && fat.EntityId != 0;
                string id = byEntity ? Id(fat.EntityId) : CellId(gridOfBlock, cell);
                if (nextById.ContainsKey(id))
                    continue;
                var entry = new BlockEntry { Id = id, Slim = slim, Grid = gridOfBlock, Cell = cell };
                nextBlocks.Add(entry);
                nextById.Add(id, entry);
            }
        }

        private void UpdatePanel(ShipScope scope, SurveyTotals totals)
        {
            panel = string.Format(Culture, "Blocks: {0}  Damaged: {1}  Unfinished: {2}\nBattery reserve: {3}",
                totals.Count, totals.Damaged, totals.Unfinished, totals.Batteries == 0
                ? "unavailable"
                : string.Format(Culture, "{0:F3} / {1:F3} MWh", totals.Energy, totals.Capacity));
            lastPanelTick = scope.Tick;
        }

        public string TerminalStatus(ShipScope scope)
        {
            if (indexed && scope.Tick - lastPanelTick >= 60)
                UpdatePanel(scope, Survey(scope));
            return panel;
        }

        public Dictionary<string, object> Read(string action, Dictionary<string, object> args, ShipScope scope)
        {
            switch (action)
            {
                case "get_ship_status":
                    CheckArgs(args);
                    return ShipStatus(scope);
                case "list_blocks":
                    CheckArgs(args, "grid_id", "type", "group", "name", "damaged", "page_size", "cursor");
                    RequireIndex();
                    return ListBlocks(args, scope);
                case "get_block":
                    CheckArgs(args, "block_id");
                    return DescribeBlock(FindBlock(ReadString(args, "block_id", 128), scope), scope, true);
                case "list_inventory":
                    CheckArgs(args, "block_id", "inventory_index", "page_size", "cursor");
                    return ListInventory(args, scope);
                case "get_production_queue":
                    CheckArgs(args, "assembler_id");
                    return QueueStatus(FindAssembler(ReadString(args, "assembler_id", 20), scope));
                case "get_block_controls":
                    CheckArgs(args, "block_id");
                    return BlockControls(FindBlock(ReadString(args, "block_id", 128), scope), scope);
                case "read_program":
                    CheckArgs(args, "block_id");
                    return ReadProgram(FindBlock(ReadString(args, "block_id", 128), scope), scope);
                case "read_custom_data":
                    CheckArgs(args, "block_id");
                    return ReadCustomData(FindBlock(ReadString(args, "block_id", 128), scope), scope);
                case "list_recipes":
                    CheckArgs(args, "assembler_id", "name", "include_blocks", "page_size", "cursor");
                    return ListRecipes(args, scope);
                default:
                    throw Error("unsupported_operation", "Unknown inspection operation.");
            }
        }

        private void RequireIndex()
        {
            if (tooLarge)
                throw Error("selection_too_large", "The selected grids exceed the supported block count.");
            if (!indexed)
                throw Error("indexing", "The game is surveying the selected grids. Try the read again shortly.");
        }

        private BlockEntry FindBlock(string id, ShipScope scope)
        {
            RequireIndex();
            BlockEntry entry;
            if (byId.TryGetValue(id, out entry) && CanRead(entry, scope))
                return entry;
            if (id.StartsWith("cell:", StringComparison.Ordinal) && id.Split(':').Length == 6)
                throw Error("reference_expired", "This cell reference comes from an older GridMCP version and has " +
                    "expired. Find the block again with list_blocks; cell references no longer expire.");
            if (id.StartsWith("cell:", StringComparison.Ordinal))
                throw Error("block_unavailable", "No accessible block occupies this cell now, or its grid changed " +
                    "(split, merge or removal). Find the block again with list_blocks.");
            throw Error("block_unavailable", "The block is absent or inaccessible in the selected grids.");
        }

        private static bool CanRead(BlockEntry entry, ShipScope scope)
        {
            if (entry.Grid.Closed || entry.Grid.MarkedForClose || entry.Slim.IsDestroyed ||
                !ReferenceEquals(entry.Grid.GetCubeBlock(entry.Cell), entry.Slim))
                return false;
            var terminal = entry.Slim.FatBlock as IMyTerminalBlock;
            if (terminal != null)
                return !terminal.Closed && !terminal.MarkedForClose && terminal.HasPlayerAccess(scope.PlayerId);
            long owner = entry.Slim.OwnerId;
            return owner == 0 || owner == scope.PlayerId;
        }

        private sealed class SurveyTotals
        {
            public int Count;
            public int Damaged;
            public int Unfinished;
            public int Batteries;
            public double Energy;
            public double Capacity;
            public double Input;
            public double Output;
            public IMyShipController Controller;
            public readonly HashSet<long> AccessibleGrids = new HashSet<long>();
        }

        private SurveyTotals Survey(ShipScope scope)
        {
            var totals = new SurveyTotals();
            foreach (var entry in blocks)
            {
                if (!CanRead(entry, scope))
                    continue;
                totals.AccessibleGrids.Add(entry.Grid.EntityId);
                totals.Count++;
                if (Damaged(entry.Slim))
                    totals.Damaged++;
                if (entry.Slim.BuildLevelRatio < 1)
                    totals.Unfinished++;
                var battery = entry.Slim.FatBlock as IMyBatteryBlock;
                if (battery != null)
                {
                    totals.Batteries++;
                    totals.Energy += battery.CurrentStoredPower;
                    totals.Capacity += battery.MaxStoredPower;
                    totals.Input += battery.CurrentInput;
                    totals.Output += battery.CurrentOutput;
                }
                var controller = entry.Slim.FatBlock as IMyShipController;
                if (controller != null && ReferenceEquals(entry.Grid, scope.Anchor.CubeGrid) &&
                    (totals.Controller == null || controller.EntityId < totals.Controller.EntityId))
                    totals.Controller = controller;
            }
            return totals;
        }

        private Dictionary<string, object> ShipStatus(ShipScope scope)
        {
            var totals = indexed ? Survey(scope) : null;
            var grids = new List<object>();
            foreach (var grid in scope.Grids)
            {
                if (ReferenceEquals(grid, scope.Anchor.CubeGrid) ||
                    (totals != null && totals.AccessibleGrids.Contains(grid.EntityId)))
                    grids.Add(Data("grid_id", Id(grid.EntityId), "name", Text(grid.CustomName),
                        "grid_size", grid.GridSizeEnum.ToString(), "static", grid.IsStatic));
                else
                    grids.Add(Data("grid_id", Id(grid.EntityId), "observations_available", false));
            }
            var data = Data("selection_revision", scope.Revision, "simulation_tick", scope.Tick,
                "interface_id", Id(scope.Anchor.EntityId), "grids", grids,
                "coverage", tooLarge ? "selection_too_large" : indexed ? "ready" : "indexing",
                "index_refreshing", indexed && (building || dirty),
                "mod_version", ModVersion);
            if (totals == null)
                return data;

            UpdatePanel(scope, totals);
            data["counts"] = Data("blocks", totals.Count, "damaged", totals.Damaged, "unfinished", totals.Unfinished);
            data["energy"] = totals.Batteries == 0 ? Data("available", false, "reason", "no_accessible_battery")
                : Data("available", true, "batteries", totals.Batteries, "stored_mwh", totals.Energy,
                    "capacity_mwh", totals.Capacity, "input_mw", totals.Input, "output_mw", totals.Output);
            var gridMatrix = scope.Anchor.CubeGrid.WorldMatrix;
            var motion = Data("coordinate_frame", "world", "position_m", Vector(gridMatrix.Translation),
                "forward", Vector(gridMatrix.Forward), "up", Vector(gridMatrix.Up));
            var controller = totals.Controller;
            if (controller != null)
            {
                motion["controller_id"] = Id(controller.EntityId);
                motion["linear_velocity_m_s"] = Vector(controller.GetShipVelocities().LinearVelocity);
                motion["angular_velocity_rad_s"] = Vector(controller.GetShipVelocities().AngularVelocity);
                motion["natural_gravity_m_s2"] = Vector(controller.GetNaturalGravity());
                motion["artificial_gravity_m_s2"] = Vector(controller.GetArtificialGravity());
                var mass = controller.CalculateShipMass();
                motion["controller_mass_kg"] = Data("base", mass.BaseMass, "total", mass.TotalMass, "physical", mass.PhysicalMass);
            }
            else
            {
                motion["velocity_available"] = false;
                motion["reason"] = "no_accessible_controller_on_anchor_grid";
            }
            data["motion"] = motion;
            return data;
        }

        private Dictionary<string, object> ListBlocks(Dictionary<string, object> args, ShipScope scope)
        {
            string gridId = ReadString(args, "grid_id", 20, "");
            string type = ReadString(args, "type", 128, "");
            string name = ReadString(args, "name", 128, "");
            string group = ReadString(args, "group", 128, "");
            bool? damaged = args.ContainsKey("damaged") ? ReadBool(args, "damaged") : (bool?)null;
            int pageSize = ReadInt(args, "page_size", 1, 100, 50);
            string query = string.Concat(gridId, "\n", type, "\n", name, "\n", group, "\n", damaged);
            var page = GetCursor(args, "blocks", query);
            if (page == null)
            {
                HashSet<long> groupIds = group.Length == 0 ? null : ResolveGroup(group, scope);
                var matches = new List<string>();
                foreach (var entry in blocks)
                {
                    var slim = entry.Slim;
                    var terminal = slim.FatBlock as IMyTerminalBlock;
                    if ((gridId.Length > 0 && Id(entry.Grid.EntityId) != gridId) ||
                        (type.Length > 0 && !Contains(slim.BlockDefinition.Id.ToString(), type)) ||
                        (damaged.HasValue && Damaged(slim) != damaged.Value) ||
                        (name.Length > 0 && (terminal == null || !Contains(terminal.CustomName, name))) ||
                        (groupIds != null && (terminal == null || !groupIds.Contains(terminal.EntityId))) ||
                        !CanRead(entry, scope))
                        continue;
                    matches.Add(entry.Id);
                }
                page = new PageCursor { Kind = "blocks", Query = query, Ids = matches };
            }
            var rows = new List<object>();
            int next = page.Offset;
            while (next < page.Ids.Count && rows.Count < pageSize)
            {
                BlockEntry entry;
                if (byId.TryGetValue(page.Ids[next++], out entry) && CanRead(entry, scope))
                    rows.Add(DescribeBlock(entry, scope, false));
            }
            return Data("blocks", rows, "next_cursor", NextCursor(page, next), "selection_revision", scope.Revision,
                "simulation_tick", scope.Tick);
        }

        private static HashSet<long> ResolveGroup(string name, ShipScope scope)
        {
            var ids = new HashSet<long>();
            foreach (var grid in scope.Grids)
            {
                var terminal = MyAPIGateway.TerminalActionsHelper.GetTerminalSystemForGrid(grid);
                var group = terminal == null ? null : terminal.GetBlockGroupWithName(name);
                if (group == null)
                    continue;
                var members = new List<Sandbox.ModAPI.Ingame.IMyTerminalBlock>();
                group.GetBlocks(members);
                foreach (var member in members)
                    ids.Add(member.EntityId);
            }
            return ids;
        }

        private static Dictionary<string, object> DescribeBlock(BlockEntry entry, ShipScope scope, bool details)
        {
            var slim = entry.Slim;
            var definition = slim.BlockDefinition.Id;
            var data = Data("block_id", entry.Id, "reference", slim.FatBlock != null && slim.FatBlock.EntityId != 0 ? "entity" : "cell",
                "grid_id", Id(entry.Grid.EntityId), "cell", Data("x", entry.Cell.X, "y", entry.Cell.Y, "z", entry.Cell.Z),
                "orientation", Data("frame", "grid", "forward", slim.Orientation.Forward.ToString(), "up", slim.Orientation.Up.ToString()),
                "definition", definition.ToString(), "type", definition.TypeId.ToString(), "subtype", definition.SubtypeName,
                "build_fraction", slim.BuildLevelRatio, "build_integrity", slim.BuildIntegrity, "integrity", slim.Integrity,
                "max_integrity", slim.MaxIntegrity, "damage", slim.CurrentDamage, "damaged", Damaged(slim),
                "unfinished", slim.BuildLevelRatio < 1, "selection_revision", scope.Revision, "simulation_tick", scope.Tick);

            var terminal = slim.FatBlock as IMyTerminalBlock;
            if (terminal != null)
            {
                data["name"] = Text(terminal.CustomName);
                data["inventory_count"] = terminal.InventoryCount;
                data["functional"] = terminal.IsFunctional;
                data["working"] = terminal.IsWorking;
                data["custom_data_length"] = (terminal.CustomData ?? "").Length;
            }
            var functional = terminal as IMyFunctionalBlock;
            if (functional != null)
                data["enabled"] = functional.Enabled;
            if (!details || terminal == null)
                return data;

            var battery = terminal as IMyBatteryBlock;
            if (battery != null)
                data["battery"] = Data("stored_mwh", battery.CurrentStoredPower, "capacity_mwh", battery.MaxStoredPower,
                    "input_mw", battery.CurrentInput, "output_mw", battery.CurrentOutput, "charge_mode", battery.ChargeMode.ToString());
            var tank = terminal as IMyGasTank;
            if (tank != null)
                data["gas_tank"] = Data("capacity_l", tank.Capacity, "filled_fraction", tank.FilledRatio,
                    "stored_l", tank.FilledRatio * tank.Capacity, "stockpile", tank.Stockpile);
            var vent = terminal as SpaceEngineers.Game.ModAPI.IMyAirVent;
            if (vent != null)
                data["air_vent"] = Data("oxygen_level", vent.GetOxygenLevel(), "status", vent.Status.ToString(),
                    "depressurize", vent.Depressurize, "can_pressurize", vent.CanPressurize,
                    "pressurization_enabled", vent.PressurizationEnabled);
            var light = terminal as IMyLightingBlock;
            if (light != null)
                // Same values as the terminal sliders (get_block_controls); the API's Falloff field differs from them.
                data["light"] = Data("radius_m", TerminalFloat(light, "Radius", light.Radius),
                    "intensity", TerminalFloat(light, "Intensity", light.Intensity),
                    "falloff", TerminalFloat(light, "Falloff", light.Falloff));
            var assembler = terminal as IMyAssembler;
            if (assembler != null)
                data["assembler"] = Data("mode", assembler.Mode.ToString(), "producing", assembler.IsProducing,
                    "cooperative", assembler.CooperativeMode, "repeat", assembler.Repeating);
            var inventories = new List<object>();
            for (int index = 0; index < terminal.InventoryCount && index < 32; index++)
            {
                var inventory = terminal.GetInventory(index);
                if (inventory != null)
                    inventories.Add(Data("index", index, "mass_kg", inventory.CurrentMass.ToString(),
                        "volume_m3", inventory.CurrentVolume.ToString(), "capacity_m3", inventory.MaxVolume.ToString()));
            }
            data["inventories"] = inventories;
            data["groups"] = BlockGroups(entry.Grid, terminal);
            var program = terminal as IMyProgrammableBlock;
            if (program != null)
                data["programmable_block"] = Data("running", program.IsRunning, "scripts_enabled", ScriptsEnabled(),
                    "code_length", (program.ProgramData ?? "").Length);
            data["controls"] = "Use get_block_controls for every terminal property and action of this block.";
            return data;
        }

        private static List<string> BlockGroups(IMyCubeGrid grid, IMyTerminalBlock block)
        {
            var names = new List<string>();
            var terminal = MyAPIGateway.TerminalActionsHelper.GetTerminalSystemForGrid(grid);
            if (terminal == null)
                return names;
            var groups = new List<Sandbox.ModAPI.Ingame.IMyBlockGroup>();
            var members = new List<Sandbox.ModAPI.Ingame.IMyTerminalBlock>();
            terminal.GetBlockGroups(groups);
            foreach (var group in groups)
            {
                members.Clear();
                group.GetBlocks(members, member => member.EntityId == block.EntityId);
                if (members.Count > 0)
                    names.Add(Text(group.Name));
                if (names.Count >= 20)
                    break;
            }
            names.Sort(StringComparer.Ordinal);
            return names;
        }

        private PageCursor GetCursor(Dictionary<string, object> args, string kind, string query)
        {
            string cursor = ReadString(args, "cursor", 128, "");
            if (cursor.Length == 0)
                return null;
            PageCursor page;
            if (!cursors.TryGetValue(cursor, out page) || page.Kind != kind || page.Query != query)
                throw Error("invalid_cursor", "Start a new page sequence for this selection and filter.");
            return page;
        }

        private string NextCursor(PageCursor page, int offset)
        {
            if (offset >= page.Ids.Count)
                return null;
            while (cursorOrder.Count >= MaxCursors)
                cursors.Remove(cursorOrder.Dequeue());
            string cursor = Guid.NewGuid().ToString("N");
            cursors.Add(cursor, new PageCursor { Kind = page.Kind, Query = page.Query, Ids = page.Ids, Offset = offset });
            cursorOrder.Enqueue(cursor);
            return cursor;
        }

        private static bool Damaged(IMySlimBlock block)
        {
            return block.CurrentDamage > 0 || block.HasDeformation;
        }

        internal static string Text(string value)
        {
            if (string.IsNullOrEmpty(value))
                return "";
            int length = Math.Min(128, value.Length);
            var safe = new System.Text.StringBuilder(length);
            for (int i = 0; i < length; i++)
            {
                char character = value[i];
                if (char.IsHighSurrogate(character) && i + 1 < length && char.IsLowSurrogate(value[i + 1]))
                {
                    safe.Append(character).Append(value[++i]);
                    continue;
                }
                bool displayControl = character == '\u061c' || character == '\u200e' || character == '\u200f' ||
                    (character >= '\u2028' && character <= '\u202e') ||
                    (character >= '\u2066' && character <= '\u2069');
                safe.Append(char.IsControl(character) || char.IsSurrogate(character) || displayControl ? ' ' : character);
            }
            return safe.ToString();
        }

        private static bool Contains(string value, string search)
        {
            return value != null && value.IndexOf(search, StringComparison.OrdinalIgnoreCase) >= 0;
        }

        private static Dictionary<string, object> Vector(Vector3D value)
        {
            return Data("x", value.X, "y", value.Y, "z", value.Z);
        }

        private static string Id(long value) { return value.ToString(Culture); }
        private static ShipCommandException Error(string code, string message) { return new ShipCommandException(code, message); }

        private static Dictionary<string, object> Data(params object[] entries)
        {
            var data = new Dictionary<string, object>(StringComparer.Ordinal);
            for (int i = 0; i < entries.Length; i += 2)
                data.Add((string)entries[i], entries[i + 1]);
            return data;
        }

        private static void CheckArgs(Dictionary<string, object> args, params string[] permitted)
        {
            foreach (var key in args.Keys)
                if (Array.IndexOf(permitted, key) < 0)
                    throw Error("invalid_arguments", "An unsupported parameter was supplied.");
        }

        private static string ReadString(Dictionary<string, object> args, string key, int maxLength, string fallback = null)
        {
            object value;
            if (!args.TryGetValue(key, out value) && fallback != null)
                return fallback;
            var text = value as string;
            if (string.IsNullOrEmpty(text) || text.Length > maxLength || text.IndexOfAny(new[] { '\r', '\n', '\0' }) >= 0)
                throw Error("invalid_arguments", "Invalid " + key + ".");
            return text;
        }

        private static int ReadInt(Dictionary<string, object> args, string key, int min, int max, int? fallback = null)
        {
            object value;
            if (!args.TryGetValue(key, out value) && fallback.HasValue)
                return fallback.Value;
            if (!(value is long) || (long)value < min || (long)value > max)
                throw Error("invalid_arguments", "Invalid " + key + ".");
            return (int)(long)value;
        }

        private static bool ReadBool(Dictionary<string, object> args, string key, bool? fallback = null)
        {
            object value;
            if (!args.TryGetValue(key, out value) && fallback.HasValue)
                return fallback.Value;
            if (!(value is bool))
                throw Error("invalid_arguments", "Invalid " + key + ".");
            return (bool)value;
        }
    }
}

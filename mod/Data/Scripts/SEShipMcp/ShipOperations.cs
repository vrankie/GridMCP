using System;
using System.Collections.Generic;
using System.Globalization;
using System.Text;
using Sandbox.Definitions;
using Sandbox.ModAPI;
using Sandbox.ModAPI.Ingame;
using VRage;
using VRage.Game;
using VRage.Game.ModAPI;
using VRage.Game.ModAPI.Ingame;
using IMyAssembler = Sandbox.ModAPI.IMyAssembler;
using IMyLightingBlock = Sandbox.ModAPI.IMyLightingBlock;
using IMyShipConnector = Sandbox.ModAPI.IMyShipConnector;
using IMyTerminalBlock = Sandbox.ModAPI.IMyTerminalBlock;
using IMyInventory = VRage.Game.ModAPI.IMyInventory;
using IMyCubeGrid = VRage.Game.ModAPI.IMyCubeGrid;

namespace SEShipMcp
{
    internal sealed partial class ShipData
    {
        private const int MaxQueueEntries = 100;
        private const int MaxInventoryStacks = 10000;
        private const int MaxRecipeResults = 8;

        private sealed class ProductionOrder
        {
            public string Id;
            public IMyAssembler Assembler;
            public MyDefinitionId Blueprint;
            public int Quantity;
            public string QueueSignature;
        }

        private sealed class QueueRemovalOrder
        {
            public string Id;
            public IMyAssembler Assembler;
            public bool All;
            public uint ItemId;
            public MyFixedPoint? Runs;
        }

        private sealed class CargoOrder
        {
            public string SourceId;
            public string DestinationId;
            public int SourceIndex;
            public int DestinationIndex;
            public IMyTerminalBlock SourceBlock;
            public IMyTerminalBlock DestinationBlock;
            public IMyInventory Source;
            public IMyInventory Destination;
            public MyItemType Type;
            public uint StackId;
            public string Unit;
            public MyFixedPoint Requested;
            public MyFixedPoint Proposed;
            public MyFixedPoint StackAmount;
        }

        public ShipOperation Prepare(string action, Dictionary<string, object> args, ShipScope scope)
        {
            object revision;
            if (!args.TryGetValue("selection_revision", out revision) || !(revision is long) || (long)revision != scope.Revision)
                throw Error("selection_changed", "Read the current selection before requesting a change.");
            switch (action)
            {
                case "set_property": return PrepareProperty(args, scope);
                case "apply_action": return PrepareAction(args, scope);
                case "stage_text": return PrepareStage(args);
                case "write_text": return PrepareText(args, scope);
                case "run_program": return PrepareRun(args, scope);
                case "queue_components": return PrepareProduction(args, scope);
                case "remove_queue_items": return PrepareQueueRemoval(args, scope);
                case "transfer_items": return PrepareCargo(args, scope);
                default: throw Error("unsupported_operation", "Unknown ship operation.");
            }
        }

        // Every ShipCommandException that leaves Execute must come from a check made before the game
        // changes; RunCommand reports it as rejected. Failures after a change must be observed instead.
        public Dictionary<string, object> Execute(ShipOperation operation, ShipScope scope)
        {
            var property = operation.State as PropertyOrder;
            if (property != null)
                return ExecuteProperty(property, scope);
            var action = operation.State as ActionOrder;
            if (action != null)
                return ExecuteAction(action, scope);
            var stage = operation.State as StageOrder;
            if (stage != null)
                return ExecuteStage(stage);
            var text = operation.State as TextOrder;
            if (text != null)
                return ExecuteText(text, scope);
            var run = operation.State as RunOrder;
            if (run != null)
                return ExecuteRun(run, scope);
            var production = operation.State as ProductionOrder;
            if (production != null)
                return ExecuteProduction(production, scope);
            var removal = operation.State as QueueRemovalOrder;
            if (removal != null)
                return ExecuteQueueRemoval(removal, scope);
            var cargo = operation.State as CargoOrder;
            if (cargo != null)
                return ExecuteCargo(cargo, scope);
            throw Error("unsupported_operation", "The operation type is unsupported.");
        }

        // Checks the references recorded with the command instead of the block index, so a recorded
        // outcome stays available while the index is rebuilt or after the same interface is rescoped.
        public bool CanObserveCommand(ShipOperation operation, ShipScope scope)
        {
            var property = operation.State as PropertyOrder;
            if (property != null)
                return CanObserveTargets(property.Targets, scope);
            var action = operation.State as ActionOrder;
            if (action != null)
                return CanObserveTargets(action.Targets, scope);
            if (operation.State is StageOrder)
                return true;
            var text = operation.State as TextOrder;
            if (text != null)
                return CanObserveBlock(text.Target.Block, scope);
            var run = operation.State as RunOrder;
            if (run != null)
                return CanObserveBlock(run.Target.Block, scope);
            var production = operation.State as ProductionOrder;
            if (production != null)
                return CanObserveBlock(production.Assembler, scope);
            var removal = operation.State as QueueRemovalOrder;
            if (removal != null)
                return CanObserveBlock(removal.Assembler, scope);
            var cargo = operation.State as CargoOrder;
            return cargo != null &&
                CanObserveInventory(cargo.SourceBlock, cargo.SourceIndex, cargo.Source, scope) &&
                CanObserveInventory(cargo.DestinationBlock, cargo.DestinationIndex, cargo.Destination, scope);
        }

        private static bool CanObserveBlock(IMyTerminalBlock block, ShipScope scope)
        {
            if (block == null || block.Closed || block.MarkedForClose)
                return false;
            var grid = block.CubeGrid;
            return grid != null && scope.Grids.Contains(grid) && block.HasPlayerAccess(scope.PlayerId) &&
                ReferenceEquals(grid.GetCubeBlock(block.Position), block.SlimBlock);
        }

        private static bool CanObserveTargets(List<ControlTarget> targets, ShipScope scope)
        {
            foreach (var target in targets)
                if (!CanObserveBlock(target.Block, scope))
                    return false;
            return true;
        }

        private static bool CanObserveInventory(IMyTerminalBlock block, int index, IMyInventory inventory, ShipScope scope)
        {
            return CanObserveBlock(block, scope) && index < block.InventoryCount &&
                ReferenceEquals(block.GetInventory(index), inventory);
        }

        private IMyAssembler FindAssembler(string id, ShipScope scope)
        {
            var assembler = FindBlock(id, scope).Slim.FatBlock as IMyAssembler;
            if (assembler == null)
                throw Error("unsupported_target", "The selected block is not an accessible assembler.");
            return assembler;
        }

        private static List<MyProductionItem> ProductionQueue(IMyAssembler assembler)
        {
            var queue = new List<MyProductionItem>();
            assembler.GetQueue(queue);
            return queue;
        }

        private static Dictionary<string, object> QueueStatus(IMyAssembler assembler)
        {
            var queue = ProductionQueue(assembler);
            var rows = new List<object>();
            for (int i = 0; i < queue.Count && i < MaxQueueEntries; i++)
            {
                var row = Data("queue_id", queue[i].ItemId.ToString(Culture), "blueprint", queue[i].BlueprintId.ToString(),
                    "run_count", Fixed(queue[i].Amount));
                var blueprint = MyDefinitionManager.Static.GetBlueprintDefinition(queue[i].BlueprintId);
                if (blueprint != null)
                    row["name"] = Text(blueprint.DisplayNameText);
                rows.Add(row);
            }
            return Data("assembler_id", Id(assembler.EntityId), "mode", assembler.Mode.ToString(), "enabled", assembler.Enabled,
                "working", assembler.IsWorking, "activity", ProductionActivity(assembler, queue.Count), "queue", rows,
                "queue_size", queue.Count, "truncated", queue.Count > rows.Count, "progress_fraction", assembler.CurrentProgress,
                "cooperative", assembler.CooperativeMode, "repeat", assembler.Repeating);
        }

        private static string ProductionActivity(IMyAssembler assembler, int count)
        {
            if (assembler.IsProducing)
                return "active";
            if (count == 0)
                return "idle";
            return assembler.IsWorking ? "queued" : "stalled";
        }

        private static string QueueSignature(List<MyProductionItem> queue)
        {
            if (queue.Count >= MaxQueueEntries)
                throw Error("queue_limit", "The assembler queue is too large to compare safely.");
            var signature = new StringBuilder();
            foreach (var item in queue)
                signature.Append(item.ItemId).Append(':').Append(item.BlueprintId).Append(':').Append(item.Amount.RawValue).Append(';');
            return signature.ToString();
        }

        // ---- Recipes: every blueprint the game lets this assembler use, vanilla or modded ---------------

        private static bool HasResults(MyBlueprintDefinitionBase blueprint)
        {
            return blueprint != null && blueprint.Results != null && blueprint.Results.Length > 0;
        }

        private static List<MyBlueprintDefinitionBase> UsableBlueprints(IMyAssembler assembler)
        {
            var usable = new List<MyBlueprintDefinitionBase>();
            foreach (var blueprint in MyDefinitionManager.Static.GetBlueprintDefinitions())
                if (HasResults(blueprint) && assembler.CanUseBlueprint(blueprint.Id))
                    usable.Add(blueprint);
            usable.Sort((a, b) => string.CompareOrdinal(a.Id.ToString(), b.Id.ToString()));
            return usable;
        }

        // Accepts a blueprint ID ("MyObjectBuilder_BlueprintDefinition/ConstructionComponent"), a blueprint subtype
        // ("ConstructionComponent"), or the item it makes ("Construction", "MyObjectBuilder_Component/Construction").
        private static MyBlueprintDefinitionBase ResolveBlueprint(IMyAssembler assembler, string name)
        {
            var byResult = new List<MyBlueprintDefinitionBase>();
            foreach (var blueprint in UsableBlueprints(assembler))
            {
                if (blueprint.Id.ToString() == name || blueprint.Id.SubtypeName == name)
                    return blueprint;
                if (blueprint.Results.Length == 1 &&
                    (blueprint.Results[0].Id.SubtypeName == name || blueprint.Results[0].Id.ToString() == name))
                    byResult.Add(blueprint);
            }
            if (byResult.Count > 1)
            {
                var components = new List<MyBlueprintDefinitionBase>();
                foreach (var blueprint in byResult)
                    if (blueprint.Results[0].Id.TypeId.ToString() == "MyObjectBuilder_Component")
                        components.Add(blueprint);
                if (components.Count == 1)
                    return components[0];
                var names = new List<string>();
                foreach (var blueprint in byResult)
                    names.Add(blueprint.Id.ToString());
                throw Error("ambiguous_recipe", "Several blueprints make '" + Text(name) + "': " +
                    Text(string.Join(", ", names)) + ". Pass the blueprint ID.");
            }
            if (byResult.Count == 1)
                return byResult[0];
            throw Error("unsupported_recipe", "This assembler has no blueprint for '" + Text(name) +
                "'. Use list_recipes for the blueprints it can make.");
        }

        private static List<object> RecipeItems(MyBlueprintDefinitionBase.Item[] items)
        {
            var rows = new List<object>();
            if (items == null)
                return rows;
            for (int i = 0; i < items.Length && i < MaxRecipeResults; i++)
                rows.Add(Data("item_type", items[i].Id.ToString(), "amount", Fixed(items[i].Amount)));
            return rows;
        }

        // The game also has a blueprint per block ("AirVent/(null)") that queues all of that block's components.
        private static bool IsBlockKit(MyBlueprintDefinitionBase blueprint)
        {
            return blueprint.Id.SubtypeName.IndexOf('/') >= 0;
        }

        private static string RecipeName(MyBlueprintDefinitionBase blueprint)
        {
            // Block kits carry the block's tooltip in their display name; keep only the first line.
            var name = blueprint.DisplayNameText ?? "";
            int end = name.IndexOfAny(new[] { '\n', '\r' });
            return Text(end >= 0 ? name.Substring(0, end) : name).Trim();
        }

        private static Dictionary<string, object> RecipeRow(MyBlueprintDefinitionBase blueprint)
        {
            var row = Data("blueprint", blueprint.Id.ToString(), "name", RecipeName(blueprint),
                "kind", IsBlockKit(blueprint) ? "block" : "item",
                "results", RecipeItems(blueprint.Results), "prerequisites", RecipeItems(blueprint.Prerequisites),
                "production_time_s", blueprint.BaseProductionTimeInSeconds);
            if (blueprint.Results.Length == 1)
                row["item"] = blueprint.Results[0].Id.SubtypeName;
            return row;
        }

        private Dictionary<string, object> ListRecipes(Dictionary<string, object> args, ShipScope scope)
        {
            string id = ReadString(args, "assembler_id", 20);
            string name = ReadString(args, "name", 128, "");
            bool blocks = ReadBool(args, "include_blocks", false);
            int size = ReadInt(args, "page_size", 1, 100, 50);
            var assembler = FindAssembler(id, scope);
            string query = id + "\n" + name + "\n" + blocks;
            var page = GetCursor(args, "recipes", query);
            if (page == null)
            {
                var ids = new List<string>();
                foreach (var blueprint in UsableBlueprints(assembler))
                {
                    if (!blocks && IsBlockKit(blueprint))
                        continue;
                    if (name.Length > 0 && !Contains(blueprint.Id.ToString(), name) &&
                        !Contains(blueprint.DisplayNameText, name) &&
                        !(blueprint.Results.Length == 1 && Contains(blueprint.Results[0].Id.ToString(), name)))
                        continue;
                    ids.Add(blueprint.Id.ToString());
                }
                page = new PageCursor { Kind = "recipes", Query = query, Ids = ids };
            }
            var rows = new List<object>();
            int next = page.Offset;
            while (next < page.Ids.Count && rows.Count < size)
            {
                MyDefinitionId blueprintId;
                if (!MyDefinitionId.TryParse(page.Ids[next++], out blueprintId))
                    continue;
                var blueprint = MyDefinitionManager.Static.GetBlueprintDefinition(blueprintId);
                if (HasResults(blueprint) && assembler.CanUseBlueprint(blueprint.Id))
                    rows.Add(RecipeRow(blueprint));
            }
            return Data("assembler_id", id, "recipes", rows, "total", page.Ids.Count, "next_cursor", NextCursor(page, next),
                "selection_revision", scope.Revision, "simulation_tick", scope.Tick);
        }

        // ---- Queue changes -----------------------------------------------------------------------------

        private ShipOperation PrepareProduction(Dictionary<string, object> args, ShipScope scope)
        {
            CheckArgs(args, "assembler_id", "component", "quantity", "selection_revision");
            string id = ReadString(args, "assembler_id", 20);
            string component = ReadString(args, "component", 160);
            int quantity = ReadInt(args, "quantity", 1, 100000);
            var assembler = FindAssembler(id, scope);
            CheckAssembler(assembler);
            var blueprint = ResolveBlueprint(assembler, component);
            VerifyIsolatedNetwork(scope);
            var queue = ProductionQueue(assembler);
            var order = new ProductionOrder { Id = id, Assembler = assembler, Blueprint = blueprint.Id,
                Quantity = quantity, QueueSignature = QueueSignature(queue) };
            return new ShipOperation { State = order };
        }

        // Any assembler type, including modded ones and survival kits: the game decides which blueprints
        // it can use. Cooperative and repeat modes are the player's choice and are reported, not refused.
        private static void CheckAssembler(IMyAssembler assembler)
        {
            if (!assembler.IsFunctional)
                throw Error("assembler_unavailable", "The assembler is not fully built or is damaged.");
            if (assembler.Mode != MyAssemblerMode.Assembly)
                throw Error("assembler_unavailable", "The assembler is in disassembly mode; switch it to assembly in the game first.");
        }

        private void CheckProduction(IMyAssembler assembler, MyDefinitionId blueprint, ShipScope scope)
        {
            CheckAssembler(assembler);
            if (!assembler.CanUseBlueprint(blueprint))
                throw Error("unsupported_recipe", "The selected assembler cannot use this blueprint.");
            VerifyIsolatedNetwork(scope);
        }

        private Dictionary<string, object> ExecuteProduction(ProductionOrder order, ShipScope scope)
        {
            var assembler = FindAssembler(order.Id, scope);
            if (!ReferenceEquals(assembler, order.Assembler))
                throw Error("target_changed", "The assembler changed before execution.");
            CheckProduction(assembler, order.Blueprint, scope);
            var before = ProductionQueue(assembler);
            if (QueueSignature(before) != order.QueueSignature)
                throw Error("queue_changed", "The production queue changed before execution.");

            assembler.AddQueueItem(order.Blueprint, (MyFixedPoint)order.Quantity);
            var after = ProductionQueue(assembler);
            bool appended = after.Count == before.Count + 1 &&
                after[after.Count - 1].BlueprintId == order.Blueprint &&
                after[after.Count - 1].Amount == (MyFixedPoint)order.Quantity;
            bool merged = after.Count == before.Count && before.Count > 0 &&
                before[before.Count - 1].BlueprintId == order.Blueprint &&
                after[after.Count - 1].Amount - before[before.Count - 1].Amount == (MyFixedPoint)order.Quantity;
            for (int i = 0; (appended || merged) && i < before.Count; i++)
            {
                if (before[i].ItemId != after[i].ItemId || before[i].BlueprintId != after[i].BlueprintId ||
                    (before[i].Amount != after[i].Amount && (!merged || i != before.Count - 1)))
                {
                    appended = false;
                    merged = false;
                }
            }
            var blueprint = MyDefinitionManager.Static.GetBlueprintDefinition(order.Blueprint);
            var data = Data("status", appended || merged ? "accepted" : "unknown", "requested_units", order.Quantity,
                "assembler_id", order.Id, "blueprint", order.Blueprint.ToString(), "run_count", order.Quantity,
                "activity", ProductionActivity(assembler, after.Count),
                "queue_observation", appended ? "appended" : merged ? "merged" : "unattributed",
                "delivery", "unverified");
            if (HasResults(blueprint))
                data["results_per_run"] = RecipeItems(blueprint.Results);
            if (appended || merged)
                data["queue_id"] = after[after.Count - 1].ItemId.ToString(Culture);
            return data;
        }

        private ShipOperation PrepareQueueRemoval(Dictionary<string, object> args, ShipScope scope)
        {
            CheckArgs(args, "assembler_id", "queue_id", "run_count", "all", "selection_revision");
            var order = new QueueRemovalOrder { Id = ReadString(args, "assembler_id", 20), All = ReadBool(args, "all", false) };
            bool line = args.ContainsKey("queue_id");
            if (order.All == line || (order.All && args.ContainsKey("run_count")))
                throw Error("invalid_arguments", "Pass either queue_id (with an optional run_count) or all = true.");
            order.Assembler = FindAssembler(order.Id, scope);
            if (line)
            {
                if (!uint.TryParse(ReadString(args, "queue_id", 10), NumberStyles.None, Culture, out order.ItemId))
                    throw Error("invalid_arguments", "Invalid queue_id.");
                if (args.ContainsKey("run_count"))
                    order.Runs = (MyFixedPoint)ReadInt(args, "run_count", 1, 100000);
                QueueIndex(ProductionQueue(order.Assembler), order.ItemId);
            }
            return new ShipOperation { State = order };
        }

        private static int QueueIndex(List<MyProductionItem> queue, uint itemId)
        {
            for (int i = 0; i < queue.Count; i++)
                if (queue[i].ItemId == itemId)
                    return i;
            throw Error("queue_item_unavailable", "The assembler queue has no line with this queue_id. Read the queue again.");
        }

        private Dictionary<string, object> ExecuteQueueRemoval(QueueRemovalOrder order, ShipScope scope)
        {
            var assembler = FindAssembler(order.Id, scope);
            if (!ReferenceEquals(assembler, order.Assembler))
                throw Error("target_changed", "The assembler changed before execution.");
            var before = ProductionQueue(assembler);
            if (order.All)
            {
                assembler.ClearQueue();
                var remaining = ProductionQueue(assembler).Count;
                return Data("status", remaining == 0 ? "completed" : before.Count > remaining ? "partial" : "unknown",
                    "assembler_id", order.Id, "removed_lines", before.Count - remaining, "queue_size", remaining,
                    "activity", ProductionActivity(assembler, remaining));
            }
            int index = QueueIndex(before, order.ItemId);
            var line = before[index];
            var runs = order.Runs.HasValue && order.Runs.Value < line.Amount ? order.Runs.Value : line.Amount;
            assembler.RemoveQueueItem(index, runs);
            var after = ProductionQueue(assembler);
            MyFixedPoint left = 0;
            foreach (var item in after)
                if (item.ItemId == order.ItemId)
                    left = item.Amount;
            var removed = line.Amount - left;
            return Data("status", removed == runs ? "completed" : removed > 0 ? "partial" : "unknown",
                "assembler_id", order.Id, "queue_id", order.ItemId.ToString(Culture), "blueprint", line.BlueprintId.ToString(),
                "removed_runs", Fixed(removed), "remaining_runs", Fixed(left), "queue_size", after.Count,
                "activity", ProductionActivity(assembler, after.Count));
        }

        private static VRage.Game.ModAPI.Ingame.IMyInventory FindInventory(BlockEntry entry, int index)
        {
            var block = entry.Slim.FatBlock as IMyTerminalBlock;
            if (block == null || index >= block.InventoryCount)
                throw Error("inventory_unavailable", "The requested inventory is not available.");
            var inventory = block.GetInventory(index);
            if (inventory == null)
                throw Error("inventory_unavailable", "The requested inventory is not available.");
            return inventory;
        }

        private Dictionary<string, object> ListInventory(Dictionary<string, object> args, ShipScope scope)
        {
            string id = ReadString(args, "block_id", 128);
            int index = ReadInt(args, "inventory_index", 0, 31, 0);
            int size = ReadInt(args, "page_size", 1, 100, 50);
            var inventory = FindInventory(FindBlock(id, scope), index);
            var stacks = ReadStacks(inventory);
            string query = id + "/" + index.ToString(Culture);
            var page = GetCursor(args, "inventory", query);
            var current = new Dictionary<string, MyInventoryItem>(StringComparer.Ordinal);
            foreach (var stack in stacks)
                current[StackKey(stack)] = stack;
            if (page == null)
            {
                var ids = new List<string>(current.Keys);
                ids.Sort(StringComparer.Ordinal);
                page = new PageCursor { Kind = "inventory", Query = query, Ids = ids };
            }
            var rows = new List<object>();
            int next = page.Offset;
            while (next < page.Ids.Count && rows.Count < size)
            {
                MyInventoryItem stack;
                if (!current.TryGetValue(page.Ids[next++], out stack))
                    continue;
                rows.Add(Data("stack_id", stack.ItemId.ToString(Culture), "item_type", stack.Type.ToString(),
                    "amount", Fixed(stack.Amount), "unit", Unit(stack.Type)));
            }
            return Data("block_id", id, "inventory_index", index, "items", rows, "next_cursor", NextCursor(page, next),
                "selection_revision", scope.Revision, "simulation_tick", scope.Tick);
        }

        private static List<MyInventoryItem> ReadStacks(VRage.Game.ModAPI.Ingame.IMyInventory inventory)
        {
            var stacks = new List<MyInventoryItem>();
            inventory.GetItems(stacks);
            if (stacks.Count > MaxInventoryStacks)
                throw Error("inventory_too_large", "This inventory exceeds the supported stack count.");
            return stacks;
        }

        private static string StackKey(MyInventoryItem stack)
        {
            return stack.ItemId.ToString("D10", Culture) + "/" + stack.Type.ToString();
        }

        private static string Fixed(MyFixedPoint amount)
        {
            return ((decimal)amount).ToString("0.######", Culture);
        }

        private static string Unit(MyItemType item)
        {
            return item.GetItemInfo().UsesFractions ? "kg" : "items";
        }

        private static MyFixedPoint ParseAmount(string value, string unit)
        {
            decimal amount;
            if (!decimal.TryParse(value, NumberStyles.AllowDecimalPoint, Culture, out amount) ||
                amount <= 0 || amount > 1000000000m ||
                decimal.Round(amount, unit == "items" ? 0 : 6) != amount)
                throw Error("invalid_amount", "The requested amount cannot be represented exactly in the requested unit.");
            return (MyFixedPoint)amount;
        }

        private ShipOperation PrepareCargo(Dictionary<string, object> args, ShipScope scope)
        {
            CheckArgs(args, "source_block_id", "source_inventory_index", "destination_block_id", "destination_inventory_index",
                "item_type", "stack_id", "amount", "unit", "up_to", "selection_revision");
            var order = new CargoOrder
            {
                SourceId = ReadString(args, "source_block_id", 20),
                SourceIndex = ReadInt(args, "source_inventory_index", 0, 31, 0),
                DestinationId = ReadString(args, "destination_block_id", 20),
                DestinationIndex = ReadInt(args, "destination_inventory_index", 0, 31, 0),
                Unit = ReadString(args, "unit", 8)
            };
            if (!uint.TryParse(ReadString(args, "stack_id", 10), NumberStyles.None, Culture, out order.StackId))
                throw Error("invalid_arguments", "Invalid stack_id.");
            MyDefinitionId itemId;
            if (!MyDefinitionId.TryParse(ReadString(args, "item_type", 128), out itemId))
                throw Error("invalid_arguments", "Invalid item_type.");
            order.Type = itemId;
            order.Requested = ParseAmount(ReadString(args, "amount", 32), order.Unit);
            bool upTo = ReadBool(args, "up_to", false);
            var source = FindBlock(order.SourceId, scope);
            var destination = FindBlock(order.DestinationId, scope);
            order.SourceBlock = source.Slim.FatBlock as IMyTerminalBlock;
            order.DestinationBlock = destination.Slim.FatBlock as IMyTerminalBlock;
            order.Source = FindInventory(source, order.SourceIndex) as IMyInventory;
            order.Destination = FindInventory(destination, order.DestinationIndex) as IMyInventory;
            if (order.Source == null || order.Destination == null || ReferenceEquals(order.Source, order.Destination))
                throw Error("inventory_unavailable", "Two different supported game inventories are required.");
            int slot;
            var stack = FindStack(order, out slot);
            if (Unit(stack.Type) != order.Unit)
                throw Error("invalid_amount", "The amount unit must match the selected stack.");
            order.StackAmount = stack.Amount;
            VerifyCargoRoute(order, scope);
            order.Proposed = CargoFit(order, stack.Amount, upTo);
            return new ShipOperation { State = order };
        }

        private static MyInventoryItem FindStack(CargoOrder order, out int slot)
        {
            var stacks = ReadStacks(order.Source);
            for (int i = 0; i < stacks.Count; i++)
            {
                if (stacks[i].ItemId == order.StackId && stacks[i].Type.Equals(order.Type))
                {
                    slot = i;
                    return stacks[i];
                }
            }
            throw Error("stack_changed", "The specified item stack is no longer available.");
        }

        private static MyFixedPoint CargoFit(CargoOrder order, MyFixedPoint available, bool upTo)
        {
            var amount = order.Requested <= available ? order.Requested : available;
            if (!upTo && amount != order.Requested)
                throw Error("insufficient_stock", "The requested stack has insufficient stock for that exact transfer.");
            if (order.Destination.CanItemsBeAdded(amount, order.Type))
                return amount;
            if (!upTo)
                throw Error("insufficient_capacity", "The destination cannot accept the exact requested amount.");

            long scale = ((MyFixedPoint)1).RawValue;
            long unit = order.Unit == "items" ? scale : 1;
            long low = 0;
            long high = amount.RawValue / unit;
            while (low < high)
            {
                long middle = low + (high - low + 1) / 2;
                if (order.Destination.CanItemsBeAdded((MyFixedPoint)((decimal)(middle * unit) / scale), order.Type))
                    low = middle;
                else
                    high = middle - 1;
            }
            if (low == 0)
                throw Error("insufficient_capacity", "The destination cannot accept this item.");
            return (MyFixedPoint)((decimal)(low * unit) / scale);
        }

        // Items can only travel between grids through the logical group (connectors, rotors, hinges, pistons).
        // Landing gear and power links share no conveyors, so they do not block a ship-only route.
        private void VerifyIsolatedNetwork(ShipScope scope)
        {
            var group = new List<IMyCubeGrid>();
            foreach (var grid in scope.Grids)
            {
                group.Clear();
                var info = grid.GetGridGroup(GridLinkTypeEnum.Logical);
                if (info != null)
                    info.GetGrids(group);
                foreach (var related in group)
                    if (!scope.Grids.Contains(related))
                        throw Error("shared_network", "A grid outside the approved selection may share the conveyor network.");
            }

            // Read connectors from the grids themselves: the block index can lag behind recent changes.
            foreach (var grid in scope.Grids)
            {
                foreach (var connector in grid.GetFatBlocks<IMyShipConnector>())
                {
                    if (connector.Status != MyShipConnectorStatus.Connected)
                        continue;
                    var other = connector.OtherConnector;
                    if (other == null || !scope.Grids.Contains(other.CubeGrid))
                        throw Error("shared_network", "A connected connector may route resources outside the approved grids.");
                }
            }
        }

        private void VerifyCargoRoute(CargoOrder order, ShipScope scope)
        {
            VerifyIsolatedNetwork(scope);
            if (!order.Source.IsConnectedTo(order.Destination) ||
                !order.Source.CanTransferItemTo(order.Destination, order.Type))
                throw Error("conveyor_unavailable", "The game reports no allowed conveyor route for this item.");
        }

        private Dictionary<string, object> ExecuteCargo(CargoOrder order, ShipScope scope)
        {
            if (!ReferenceEquals(FindInventory(FindBlock(order.SourceId, scope), order.SourceIndex), order.Source) ||
                !ReferenceEquals(FindInventory(FindBlock(order.DestinationId, scope), order.DestinationIndex), order.Destination))
                throw Error("target_changed", "An inventory changed before execution.");
            int index;
            var stack = FindStack(order, out index);
            if (stack.Amount != order.StackAmount || stack.Amount < order.Proposed ||
                !order.Destination.CanItemsBeAdded(order.Proposed, order.Type))
                throw Error("inventory_changed", "The source stack or destination capacity changed before execution.");
            VerifyCargoRoute(order, scope);

            var beforeSource = order.Source.GetItemAmount(order.Type);
            var beforeDestination = order.Destination.GetItemAmount(order.Type);
            bool accepted = order.Source.TransferItemTo(order.Destination, index, null, true, order.Proposed, true);
            var changeSource = beforeSource - order.Source.GetItemAmount(order.Type);
            var changeDestination = order.Destination.GetItemAmount(order.Type) - beforeDestination;
            bool comparable = changeSource == changeDestination && changeSource >= (MyFixedPoint)0 && changeSource <= order.Proposed;
            string state = comparable && accepted && changeSource == order.Proposed ? "completed"
                : comparable && changeSource > (MyFixedPoint)0 ? "partial"
                : comparable && !accepted ? "rejected" : "unknown";
            return Data("status", state, "requested_amount", Fixed(order.Requested), "attempted_amount", Fixed(order.Proposed),
                "source_decrease", Fixed(changeSource), "destination_increase", Fixed(changeDestination),
                "unit", order.Unit, "observed_moved", comparable ? Fixed(changeSource) : null);
        }
    }
}

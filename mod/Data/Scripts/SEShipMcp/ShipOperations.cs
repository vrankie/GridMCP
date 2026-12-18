using System;
using System.Collections.Generic;
using System.Globalization;
using System.Text;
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
        internal static readonly bool CargoTransfersValidated = false;
        private const int MaxQueueEntries = 100;
        private const int MaxInventoryStacks = 10000;
        private static readonly Dictionary<string, string> Blueprints = new Dictionary<string, string>(StringComparer.Ordinal)
        {
            { "SteelPlate", "SteelPlate" },
            { "Construction", "ConstructionComponent" },
            { "Girder", "GirderComponent" },
            { "MetalGrid", "MetalGrid" },
            { "InteriorPlate", "InteriorPlate" },
            { "SmallTube", "SmallTube" },
            { "LargeTube", "LargeTube" },
            { "Motor", "MotorComponent" },
            { "Display", "Display" },
            { "BulletproofGlass", "BulletproofGlass" },
            { "Computer", "ComputerComponent" }
        };

        private sealed class ProductionOrder
        {
            public string Id;
            public IMyAssembler Assembler;
            public MyDefinitionId Blueprint;
            public int Quantity;
            public string QueueSignature;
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
                rows.Add(Data("queue_id", queue[i].ItemId.ToString(Culture), "blueprint", queue[i].BlueprintId.ToString(),
                    "run_count", Fixed(queue[i].Amount)));
            return Data("assembler_id", Id(assembler.EntityId), "mode", assembler.Mode.ToString(), "enabled", assembler.Enabled,
                "working", assembler.IsWorking, "activity", ProductionActivity(assembler, queue.Count), "queue", rows,
                "queue_size", queue.Count, "truncated", queue.Count > rows.Count, "progress_fraction", assembler.CurrentProgress);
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

        private ShipOperation PrepareProduction(Dictionary<string, object> args, ShipScope scope)
        {
            CheckArgs(args, "assembler_id", "component", "quantity", "selection_revision");
            string id = ReadString(args, "assembler_id", 20);
            string component = ReadString(args, "component", 48);
            string subtype;
            if (!Blueprints.TryGetValue(component, out subtype))
                throw Error("unsupported_recipe", "The requested component is outside the reviewed recipe allowlist.");
            int quantity = ReadInt(args, "quantity", 1, 100000);
            var blueprint = MyDefinitionId.Parse("MyObjectBuilder_BlueprintDefinition/" + subtype);
            var assembler = FindAssembler(id, scope);
            CheckProduction(assembler, blueprint, scope);
            var queue = ProductionQueue(assembler);
            var order = new ProductionOrder { Id = id, Assembler = assembler, Blueprint = blueprint,
                Quantity = quantity, QueueSignature = QueueSignature(queue) };
            return new ShipOperation { State = order };
        }

        private void CheckProduction(IMyAssembler assembler, MyDefinitionId blueprint, ShipScope scope)
        {
            string subtype = assembler.BlockDefinition.SubtypeName;
            if (subtype != "LargeAssembler" && subtype != "BasicAssembler" && subtype != "LargeAssemblerIndustrial")
                throw Error("unsupported_target", "This assembler definition is outside the reviewed allowlist.");
            if (!assembler.IsFunctional || assembler.Mode != MyAssemblerMode.Assembly || assembler.CooperativeMode || assembler.Repeating)
                throw Error("assembler_unavailable", "Use a functional assembler in assembly mode with cooperative and repeat modes off.");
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
            return Data("status", appended || merged ? "accepted" : "unknown", "requested_units", order.Quantity,
                "assembler_id", order.Id, "blueprint", order.Blueprint.ToString(), "run_count", order.Quantity,
                "activity", ProductionActivity(assembler, after.Count),
                "queue_observation", appended ? "appended" : merged ? "merged" : "unattributed",
                "delivery", "unverified");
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
            if (!CargoTransfersValidated)
                throw Error("capability_unavailable", "Cargo transfers require Survival conveyor validation on this release.");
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
            if (!CargoTransfersValidated)
                throw Error("capability_unavailable", "Cargo transfers require Survival conveyor validation on this release.");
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

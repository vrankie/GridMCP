using System;
using System.Collections.Generic;
using Sandbox.Common.ObjectBuilders;
using Sandbox.ModAPI;
using VRage.Game.Components;
using VRage.Game.ModAPI;
using VRage.ModAPI;
using VRage.ObjectBuilders;

namespace SEShipMcp
{
    [MyEntityComponentDescriptor(typeof(MyObjectBuilder_UpgradeModule), false, "SEShipMcpLarge", "SEShipMcpSmall")]
    public sealed class ShipInterfaceLogic : MyGameLogicComponent
    {
        private ShipBridge _session;
        private IMyUpgradeModule _block;

        public override void Init(MyObjectBuilder_EntityBase objectBuilder)
        {
            base.Init(objectBuilder);
            NeedsUpdate |= MyEntityUpdateEnum.BEFORE_NEXT_FRAME;
        }

        public override void OnAddedToScene()
        {
            base.OnAddedToScene();
            NeedsUpdate |= MyEntityUpdateEnum.BEFORE_NEXT_FRAME;
        }

        public override void UpdateOnceBeforeFrame()
        {
            var block = Entity as IMyUpgradeModule;
            if (block == null || block.Closed || block.MarkedForClose || !block.InScene)
                return;
            var session = ShipBridge.Current;
            if (session == null)
            {
                NeedsUpdate |= MyEntityUpdateEnum.BEFORE_NEXT_FRAME;
                return;
            }
            _session = session;
            _block = block;
            session.RegisterInterface(block);
        }

        public override void OnRemovedFromScene()
        {
            Unregister();
            base.OnRemovedFromScene();
        }

        public override void Close()
        {
            Unregister();
            base.Close();
        }

        private void Unregister()
        {
            if (_session != null)
                _session.UnregisterInterface(_block);
            _session = null;
            _block = null;
        }
    }

    public sealed partial class ShipBridge
    {
        private const int CatalogLimit = 64;
        private readonly Dictionary<long, IMyUpgradeModule> _interfaces = new Dictionary<long, IMyUpgradeModule>();
        private BridgeSelection _selection = new BridgeSelection();
        private BridgeSelection _candidate = new BridgeSelection();
        private IMyUpgradeModule _active;
        private bool _activeInvalidated;
        private string _lastOperation = "";
        internal static ShipBridge Current { get; private set; }

        public override void LoadData()
        {
            Current = this;
        }

        internal void RegisterInterface(IMyUpgradeModule block)
        {
            _interfaces[block.EntityId] = block;
            _nextSample = 0;
        }

        internal void UnregisterInterface(IMyUpgradeModule block)
        {
            if (!ReferenceEquals(GetInterface(block.EntityId), block))
                return;
            _interfaces.Remove(block.EntityId);
            _nextSample = 0;
            if (ReferenceEquals(_active, block))
                _activeInvalidated = true;
        }

        private IMyUpgradeModule GetInterface(long id)
        {
            IMyUpgradeModule block;
            return _interfaces.TryGetValue(id, out block) ? block : null;
        }

        private static bool IsInterface(IMyTerminalBlock block)
        {
            return block is IMyUpgradeModule &&
                (block.BlockDefinition.SubtypeName == "SEShipMcpLarge" ||
                 block.BlockDefinition.SubtypeName == "SEShipMcpSmall");
        }

        private bool IsAvailable(IMyUpgradeModule block)
        {
            if (block == null || !ReferenceEquals(GetInterface(block.EntityId), block) || !MayUse(block) ||
                !block.IsFunctional || !block.Enabled || !block.InScene)
                return false;
            var grid = block.CubeGrid;
            // Projector previews have no grid physics and must never be selectable.
            return grid != null && !grid.Closed && !grid.MarkedForClose && grid.InScene &&
                grid.Save && grid.Physics != null &&
                ReferenceEquals(grid.GetCubeBlock(block.Position), block.SlimBlock);
        }

        private bool HasAvailableInterface()
        {
            foreach (var block in _interfaces.Values)
                if (IsAvailable(block))
                    return true;
            return false;
        }

        private bool CheckActive(long now)
        {
            if (_active == null)
                return false;
            if (_activeInvalidated || !IsAvailable(_active) || _scope.PlayerId != MyAPIGateway.Session.Player.IdentityId)
                SetActive(null, now);
            else if (_selection.IsCurrent(_active.CubeGrid))
                return true;
            else
                SetActive(_active, now);
            return _active != null;
        }

        private void SetActive(IMyUpgradeModule block, long now)
        {
            Activate(block != null && PrepareSelection(block) ? block : null, now);
        }

        // Builds the scope of a candidate interface in the spare selection, leaving the current one intact.
        private bool PrepareSelection(IMyUpgradeModule block)
        {
            return _candidate.Initialize(block.CubeGrid, MyAPIGateway.Session.Player.IdentityId);
        }

        // Switches to a prepared candidate, or to the neutral scope when block is null.
        private void Activate(IMyUpgradeModule block, long now)
        {
            // Re-initializing the same interface after a grid change keeps the block index and the
            // recorded command outcomes; ShipData resets itself when the grid list differs.
            var rescope = block != null && ReferenceEquals(block, _active);
            if (_active != null)
            {
                _active.EnabledChanged -= InvalidateEnabled;
                _active.OwnershipChanged -= InvalidateOwner;
            }
            _scope = null;
            _active = null;
            _activeInvalidated = false;
            _lastOperation = "";
            _revision++;
            if (rescope)
                _ship.ClearCursors();
            else
                _ship.Reset();
            ResetReceipts(rescope);
            _selection.Clear();
            if (block != null)
            {
                var prepared = _candidate;
                _candidate = _selection;
                _selection = prepared;
                _active = block;
                _active.EnabledChanged += InvalidateEnabled;
                _active.OwnershipChanged += InvalidateOwner;
                _scope = new ShipScope
                {
                    Anchor = block, PlayerId = MyAPIGateway.Session.Player.IdentityId, Revision = _revision,
                    Tick = _tick, Grids = _selection.Grids()
                };
            }
            _nextSample = now;
        }

        private void ClearInterfaces(long now)
        {
            if (_active != null)
                SetActive(null, now);
            _interfaces.Clear();
            if (ReferenceEquals(Current, this))
                Current = null;
            ResetConnection(now);
        }

        private void InvalidateEnabled(IMyTerminalBlock block)
        {
            var functional = block as IMyFunctionalBlock;
            if (functional != null && !functional.Enabled)
                _activeInvalidated = true;
        }

        private void InvalidateOwner(IMyTerminalBlock block)
        {
            _activeInvalidated = true;
        }

        private Dictionary<string, object> ListShips()
        {
            var ships = new List<object>();
            var grids = new HashSet<long>();
            var ordered = new List<long>(_interfaces.Keys);
            ordered.Sort();
            var otherCount = 0;
            var otherLimit = CatalogLimit - (_active != null ? 1 : 0);
            var truncated = false;
            // If several enabled interfaces share one grid, retain the current interface's ID.
            if (_active != null)
                grids.Add(_active.CubeGrid.EntityId);
            foreach (var id in ordered)
            {
                var block = _interfaces[id];
                if (!IsAvailable(block))
                    continue;
                var grid = block.CubeGrid;
                var current = ReferenceEquals(block, _active);
                if (!current)
                {
                    if (!grids.Add(grid.EntityId))
                        continue;
                    if (otherCount >= otherLimit)
                    {
                        truncated = true;
                        continue;
                    }
                    otherCount++;
                }
                ships.Add(new Dictionary<string, object>
                {
                    { "grid_id", BridgeWire.Number(grid.EntityId) },
                    { "interface_id", BridgeWire.Number(block.EntityId) },
                    { "name", ShipData.Text(grid.CustomName) },
                    { "static", grid.IsStatic },
                    { "ship_or_station", grid.IsStatic ? "station" : "ship" },
                    { "access", "on" },
                    { "current", current }
                });
            }
            var result = new Dictionary<string, object> { { "ships", ships }, { "selection_revision", _revision } };
            if (truncated)
                result["truncated"] = true;
            return result;
        }

        private Dictionary<string, object> SelectShip(Dictionary<string, object> args, long now)
        {
            object id;
            object revision;
            long interfaceId;
            if (args.Count != 2 || !args.TryGetValue("interface_id", out id) || !(id is string) ||
                !BridgeWire.TryEntityId((string)id, out interfaceId) || interfaceId == 0 ||
                !args.TryGetValue("selection_revision", out revision) || !(revision is long))
                throw new ShipCommandException("invalid_arguments", "Provide a decimal interface ID and the current selection revision.");
            if ((long)revision != _revision)
                throw new ShipCommandException("selection_changed", "List the currently enabled ships and stations again.");
            var block = GetInterface(interfaceId);
            if (!IsAvailable(block))
                throw new ShipCommandException("interface_unavailable", "This interface is disabled, absent or inaccessible.");
            if (!ReferenceEquals(_active, block))
            {
                // A refused candidate leaves the current selection and its revision unchanged.
                if (!PrepareSelection(block))
                    throw new ShipCommandException("scope_unavailable", "The mechanical ship scope exceeds the supported bounds.");
                Activate(block, now);
            }
            return new Dictionary<string, object>
            {
                { "interface_id", BridgeWire.Number(interfaceId) }, { "selection_revision", _revision }
            };
        }
    }
}

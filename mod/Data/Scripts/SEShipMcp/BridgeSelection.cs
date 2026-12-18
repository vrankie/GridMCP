using System;
using System.Collections.Generic;
using Sandbox.ModAPI;
using VRage.Game.ModAPI;

namespace SEShipMcp
{
    internal sealed class ShipScope
    {
        internal IMyTerminalBlock Anchor { get; set; }
        internal long PlayerId { get; set; }
        internal long Revision { get; set; }
        internal long Tick { get; set; }
        internal List<IMyCubeGrid> Grids { get; set; }
    }

    internal sealed class ShipOperation
    {
        internal object State { get; set; }
    }

    internal sealed class ShipCommandException : Exception
    {
        internal string Code { get; private set; }

        internal ShipCommandException(string code, string message) : base(message)
        {
            Code = code;
        }
    }

    internal sealed class BridgeSelection
    {
        private const int MaxGrids = 128;
        private const int MaxConnections = 512;
        private readonly List<IMyCubeGrid> _mechanical = new List<IMyCubeGrid>();
        private readonly List<IMyCubeGrid> _reachable = new List<IMyCubeGrid>();
        private readonly List<IMyCubeGrid> _probe = new List<IMyCubeGrid>();
        private readonly List<IMyMechanicalConnectionBlock> _connections = new List<IMyMechanicalConnectionBlock>();
        private readonly List<IMyShipConnector> _connectors = new List<IMyShipConnector>();
        private IMyCubeGrid _root;
        private long _player;
        private bool _changed;

        internal bool Initialize(IMyCubeGrid grid, long player)
        {
            Clear();
            _root = grid;
            _player = player;
            if (!ReadGroup(grid))
            {
                Clear();
                return false;
            }
            foreach (var member in _probe)
            {
                _mechanical.Add(member);
                member.OnGridMerge += MarkGridChange;
                member.OnGridSplit += MarkGridChange;
                member.OnBlockAdded += CheckConnectionBlock;
                member.OnBlockRemoved += CheckConnectionBlock;
                member.OnBlockOwnershipChanged += MarkOwnershipChange;

                foreach (var block in member.GetFatBlocks<IMyMechanicalConnectionBlock>())
                {
                    if (!(block is IMyMotorStator) && !(block is IMyPistonBase))
                        continue;
                    if (_connections.Count >= MaxConnections)
                    {
                        Clear();
                        return false;
                    }
                    _connections.Add(block);
                    block.OnAttachedChanged += MarkAttachmentChange;
                    block.OwnershipChanged += MarkConnectionOwnershipChange;
                }

                // Like a programmable block's terminal system, the scope also reaches docked grids.
                foreach (var connector in member.GetFatBlocks<IMyShipConnector>())
                {
                    if (_connections.Count + _connectors.Count >= MaxConnections)
                    {
                        Clear();
                        return false;
                    }
                    _connectors.Add(connector);
                    connector.OwnershipChanged += MarkConnectionOwnershipChange;
                }
            }

            var ids = new HashSet<long> { grid.EntityId };
            for (var pass = 0; pass < _mechanical.Count && Grow(ids); pass++)
            {
                // Grow to a fixed point so a rotor or piston can be traversed from either side.
            }
            foreach (var member in _mechanical)
                if (ids.Contains(member.EntityId))
                    _reachable.Add(member);
            return true;
        }

        private bool Grow(HashSet<long> ids)
        {
            var before = ids.Count;
            foreach (var connection in _connections)
            {
                var top = connection.TopGrid;
                var bottom = connection.CubeGrid;
                if (top == null || bottom == null || connection.Closed || connection.MarkedForClose ||
                    !connection.HasPlayerAccess(_player))
                    continue;
                if (ids.Contains(bottom.EntityId) && CanInclude(top))
                    ids.Add(top.EntityId);
                else if (ids.Contains(top.EntityId) && CanInclude(bottom))
                    ids.Add(bottom.EntityId);
            }
            foreach (var connector in _connectors)
            {
                var other = connector.Status == Sandbox.ModAPI.Ingame.MyShipConnectorStatus.Connected
                    ? connector.OtherConnector : null;
                if (other == null || connector.Closed || connector.MarkedForClose ||
                    !connector.HasPlayerAccess(_player) || !other.HasPlayerAccess(_player))
                    continue;
                var near = connector.CubeGrid;
                var far = other.CubeGrid;
                if (near == null || far == null)
                    continue;
                if (ids.Contains(near.EntityId) && CanInclude(far))
                    ids.Add(far.EntityId);
                else if (ids.Contains(far.EntityId) && CanInclude(near))
                    ids.Add(near.EntityId);
            }
            return before != ids.Count;
        }

        private bool CanInclude(IMyCubeGrid grid)
        {
            return _probe.Contains(grid) &&
                (ReferenceEquals(_root, grid) || grid.BigOwners.Count == 0 || grid.BigOwners.Contains(_player));
        }

        private bool ReadGroup(IMyCubeGrid grid)
        {
            if (grid == null || grid.Closed || grid.MarkedForClose)
                return false;
            _probe.Clear();
            // The logical group holds mechanically attached and connector-docked grids.
            var group = grid.GetGridGroup(GridLinkTypeEnum.Logical);
            if (group != null)
                group.GetGrids(_probe);
            if (!_probe.Contains(grid))
                _probe.Add(grid);
            if (_probe.Count > MaxGrids)
                return false;
            foreach (var member in _probe)
                if (member.Closed || member.MarkedForClose)
                    return false;
            _probe.Sort(CompareGrid);
            return true;
        }

        internal bool IsCurrent(IMyCubeGrid grid)
        {
            if (_changed || !ReferenceEquals(_root, grid) || !ReadGroup(grid) ||
                _probe.Count != _mechanical.Count)
                return false;
            for (var i = 0; i < _probe.Count; i++)
                if (!ReferenceEquals(_probe[i], _mechanical[i]))
                    return false;
            return true;
        }

        internal List<IMyCubeGrid> Grids()
        {
            return new List<IMyCubeGrid>(_reachable);
        }

        internal void Clear()
        {
            foreach (var member in _mechanical)
            {
                member.OnGridMerge -= MarkGridChange;
                member.OnGridSplit -= MarkGridChange;
                member.OnBlockAdded -= CheckConnectionBlock;
                member.OnBlockRemoved -= CheckConnectionBlock;
                member.OnBlockOwnershipChanged -= MarkOwnershipChange;
            }
            foreach (var connection in _connections)
            {
                connection.OnAttachedChanged -= MarkAttachmentChange;
                connection.OwnershipChanged -= MarkConnectionOwnershipChange;
            }
            foreach (var connector in _connectors)
                connector.OwnershipChanged -= MarkConnectionOwnershipChange;
            _root = null;
            _player = 0;
            _changed = false;
            _mechanical.Clear();
            _reachable.Clear();
            _probe.Clear();
            _connections.Clear();
            _connectors.Clear();
        }

        private static int CompareGrid(IMyCubeGrid a, IMyCubeGrid b)
        {
            return a.EntityId.CompareTo(b.EntityId);
        }

        private void MarkGridChange(IMyCubeGrid original, IMyCubeGrid changed)
        {
            _changed = true;
        }

        private void CheckConnectionBlock(IMySlimBlock block)
        {
            if (block.FatBlock is IMyMotorStator || block.FatBlock is IMyPistonBase || block.FatBlock is IMyShipConnector)
                _changed = true;
        }

        private void MarkAttachmentChange(IMyMechanicalConnectionBlock block)
        {
            _changed = true;
        }

        private void MarkOwnershipChange(IMyCubeGrid grid)
        {
            _changed = true;
        }

        private void MarkConnectionOwnershipChange(IMyTerminalBlock block)
        {
            _changed = true;
        }
    }
}

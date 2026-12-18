using System;
using System.Collections.Generic;
using System.Text;
using Sandbox.ModAPI;
using Sandbox.ModAPI.Interfaces.Terminal;
using VRage.Game.ModAPI;
using VRage.Utils;

namespace SEShipMcp
{
    public sealed partial class ShipBridge
    {
        private IMyTerminalBlock _panel;
        private ShipScope _panelScope;
        private string _localStatus = "";
        private long _nextLocalSample;

        private void RegisterTerminal()
        {
            if (_terminalRegistered || MyAPIGateway.TerminalControls == null)
                return;
            MyAPIGateway.TerminalControls.CustomControlGetter += GetControls;
            _terminalRegistered = true;
            MyLog.Default.WriteLineAndConsole("[SEShipMcp] Offline ship interface loaded (transport v3).");
        }

        private void UnregisterTerminal()
        {
            if (_terminalRegistered && MyAPIGateway.TerminalControls != null)
                MyAPIGateway.TerminalControls.CustomControlGetter -= GetControls;
            _terminalRegistered = false;
        }

        private static bool IsControlPanel()
        {
            return MyAPIGateway.Gui != null && MyAPIGateway.Gui.GetCurrentScreen == MyTerminalPageEnum.ControlPanel;
        }

        private void GetControls(IMyTerminalBlock block, List<IMyTerminalControl> controls)
        {
            if (IsControlPanel() && !ReferenceEquals(_panel, block))
            {
                CloseLocalPanel();
                if (!IsInterface(block) || !MayUse(block))
                    return;
                _panel = block;
                _panel.AppendingCustomInfo += AppendInfo;
            }
        }

        private void AppendInfo(IMyTerminalBlock block, StringBuilder info)
        {
            if (!MayUse(block))
                return;
            info.AppendLine().AppendLine("Ship companion");
            info.Append("Interface ID: ").Append(block.EntityId).AppendLine();
            info.AppendLine(IsAvailable(block as IMyUpgradeModule) ? "Adapter access: On" : "Adapter access: Off");
            if (ReferenceEquals(_active, block))
            {
                info.AppendLine("Adapter selection: This interface");
                if (_lastOperation.Length > 0)
                    info.Append("Last request: ").AppendLine(_lastOperation);
            }
            info.AppendLine(_localStatus);
        }

        private void UpdateLocalPanel()
        {
            if (_panel == null)
                return;
            if (!IsControlPanel() || !MayUse(_panel))
            {
                CloseLocalPanel();
                return;
            }
            try
            {
                if (ReferenceEquals(_active, _panel))
                {
                    ResetLocalScope();
                    _localStatus = _ship.TerminalStatus(_scope);
                }
                else
                {
                    if (_panelScope == null || !ReferenceEquals(_panelScope.Grids[0], _panel.CubeGrid))
                    {
                        ResetLocalScope();
                        _panelScope = new ShipScope
                        {
                            Anchor = _panel, PlayerId = MyAPIGateway.Session.Player.IdentityId,
                            Revision = Math.Max(1L, _tick), Grids = new List<IMyCubeGrid> { _panel.CubeGrid }
                        };
                    }
                    _panelScope.Tick = _tick;
                    _localShip.Advance(_panelScope);
                    _localStatus = _localShip.TerminalStatus(_panelScope);
                }
            }
            catch (Exception)
            {
                _localStatus = "Local ship measurements are unavailable.";
            }
            if (_tick >= _nextLocalSample)
            {
                _nextLocalSample = _tick + 60;
                RefreshPanel();
            }
        }

        private void RefreshPanel()
        {
            if (_panel == null || _panel.Closed || _panel.MarkedForClose)
                return;
            _panel.RefreshCustomInfo();
            _panel.SetDetailedInfoDirty();
        }

        private void ResetLocalScope()
        {
            if (_panelScope == null)
                return;
            _localShip.Reset();
            _panelScope = null;
        }

        private void CloseLocalPanel()
        {
            if (_panel != null)
                _panel.AppendingCustomInfo -= AppendInfo;
            _panel = null;
            ResetLocalScope();
            _localStatus = "";
            _nextLocalSample = 0;
        }
    }
}

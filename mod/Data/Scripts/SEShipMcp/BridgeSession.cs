using System;
using System.Collections.Generic;
using Sandbox.ModAPI;
using VRage.Game;
using VRage.Game.Components;
using VRage.Game.ModAPI;
using VRage.Utils;

namespace SEShipMcp
{
    internal sealed class BridgeAnswer
    {
        internal bool Error;
        internal Dictionary<string, object> Data;

        internal static BridgeAnswer Success(Dictionary<string, object> data)
        {
            return new BridgeAnswer { Data = data };
        }

        internal static BridgeAnswer Failure(string code, string message)
        {
            return new BridgeAnswer
            {
                Error = true,
                Data = new Dictionary<string, object> { { "code", code }, { "message", message } }
            };
        }
    }

    [MySessionComponentDescriptor(MyUpdateOrder.BeforeSimulation)]
    public sealed partial class ShipBridge : MySessionComponentBase
    {
        private const long HeartbeatTimeout = 3000;
        private const long RequestDuration = 30000;
        private const long PollInterval = 100;
        private const long SampleInterval = 1000;
        private const int RequestHistoryLimit = 32;
        private const int CommandHistoryLimit = 64;

        private sealed class Command
        {
            internal ShipOperation Operation;
            internal Dictionary<string, object> Result;
        }

        private sealed class Receipt
        {
            internal BridgeEnvelope Request;
            internal BridgeAnswer Answer;
        }

        private readonly ShipData _ship = new ShipData();
        private readonly ShipData _localShip = new ShipData();
        private readonly Dictionary<long, Receipt> _receipts = new Dictionary<long, Receipt>();
        private readonly Queue<long> _receiptOrder = new Queue<long>();
        private readonly Dictionary<long, Command> _commands = new Dictionary<long, Command>();
        private readonly Queue<long> _commandOrder = new Queue<long>();
        private ShipScope _scope;
        private long _revision = 1;
        private long _tick;
        private long _stateSequence;
        private string _session = Guid.NewGuid().ToString("N");
        private string _client = "";
        private long _contactSequence;
        private long _lastContact;
        private long _contactExpiry;
        private long _requestFloor;
        private string _lastAcknowledged = "";
        private string _lastWriteFailed = "";
        private Receipt _selectionReceipt;
        private long _lastClock;
        private long _nextPoll;
        private long _nextSample;
        private bool _terminalRegistered;

        public override void BeforeStart()
        {
            if (IsOfflineWorld())
                RegisterTerminal();
        }

        public override void UpdateBeforeSimulation()
        {
            _tick++;
            if (!_terminalRegistered)
            {
                if (_tick % 60 == 1 && IsOfflineWorld())
                    RegisterTerminal();
                return;
            }
            var now = BridgeWire.Now();
            try
            {
                CheckConnectionTime(now);
                if (CheckActive(now))
                {
                    _scope.Tick = _tick;
                    _ship.Advance(_scope);
                }
                now = BridgeWire.Now();
                CheckConnectionTime(now);
                if (now >= _nextPoll)
                {
                    _nextPoll = now + PollInterval;
                    if (HasAvailableInterface())
                    {
                        PollContact(now);
                        if (_client.Length > 0 && !SelectionAwaitingResult(now))
                            PollRequest(now);
                    }
                    else if (_client.Length > 0)
                        ResetConnection(now);
                }
                if (_selectionReceipt == null && now >= _nextSample)
                    Publish(now);
                UpdateLocalPanel();
            }
            catch (Exception error)
            {
                LogBridgeError("Bridge update", error);
                ResetConnection(now);
                _nextPoll = _nextSample = now + SampleInterval;
                PublishState(now, false, new Dictionary<string, object>());
            }
        }

        protected override void UnloadData()
        {
            var now = BridgeWire.Now();
            ClearInterfaces(now);
            if (_terminalRegistered)
                PublishState(now, false, new Dictionary<string, object>());
            CloseLocalPanel();
            UnregisterTerminal();
        }

        private static bool IsOfflineWorld()
        {
            return MyAPIGateway.Session != null && MyAPIGateway.Session.OnlineMode == MyOnlineModeEnum.OFFLINE &&
                MyAPIGateway.Utilities != null && !MyAPIGateway.Utilities.IsDedicated;
        }

        private static bool MayUse(IMyTerminalBlock block)
        {
            return IsOfflineWorld() && MyAPIGateway.Session.Player != null && block != null &&
                !block.Closed && !block.MarkedForClose &&
                (block.OwnerId == 0 || block.OwnerId == MyAPIGateway.Session.Player.IdentityId) &&
                block.HasLocalPlayerAccess();
        }

        private void CheckConnectionTime(long now)
        {
            if (now < _lastClock || _client.Length > 0 && !ContactIsFresh(now))
                ResetConnection(now);
            _lastClock = now;
        }

        private static void LogBridgeError(string area, Exception error)
        {
            MyLog.Default.WriteLineAndConsole("[SEShipMcp] " + area + " failed.\n" + error.StackTrace);
        }

        private bool ContactIsFresh(long now)
        {
            return _client.Length > 0 && now >= _lastContact && now - _lastContact < HeartbeatTimeout &&
                now < _contactExpiry;
        }

        private void PollContact(long now)
        {
            var contact = BridgeWire.Read(true);
            if (contact == null || contact.Session != _session || contact.Expires <= now ||
                contact.Expires - now > HeartbeatTimeout || contact.Number <= _contactSequence)
                return;
            if (_client.Length == 0)
            {
                _client = contact.Client;
                _nextSample = now;
            }
            else if (contact.Client != _client)
                return;
            _contactSequence = contact.Number;
            _lastContact = now;
            _contactExpiry = contact.Expires;
        }

        private bool MatchesSelection(BridgeEnvelope record)
        {
            return record != null && record.Session == _session && record.Interface == ActiveId() &&
                record.Revision == _revision;
        }

        private string ActiveId()
        {
            return _active == null ? "0" : BridgeWire.Number(_active.EntityId);
        }

        private bool SelectionAwaitingResult(long now)
        {
            if (_selectionReceipt == null)
                return false;
            var receipt = _selectionReceipt;
            if (BridgeWire.WriteResult(receipt.Request, receipt.Answer) || now >= receipt.Request.Expires)
                _selectionReceipt = null;
            return _selectionReceipt != null;
        }

        private void PollRequest(long now)
        {
            var request = BridgeWire.Read(false);
            if (!MatchesSelection(request) || request.Client != _client || !ContactIsFresh(now) ||
                request.Original == _lastAcknowledged)
                return;

            BridgeAnswer answer;
            Receipt receipt;
            if (_receipts.TryGetValue(request.Number, out receipt))
                answer = RepeatReceipt(request, receipt, now);
            else if (request.Number <= _requestFloor)
                answer = BridgeAnswer.Failure("replayed", "This request ID has already passed.");
            else
            {
                _requestFloor = request.Number;
                answer = AnswerNew(request, now);
                if (request.Session != _session)
                    return;
                if (_receiptOrder.Count == RequestHistoryLimit)
                    _receipts.Remove(_receiptOrder.Dequeue());
                _receiptOrder.Enqueue(request.Number);
                _receipts.Add(request.Number, new Receipt
                {
                    Request = request,
                    Answer = answer.Error || _commands.ContainsKey(request.Number) ? answer : null
                });
                if (_active != null && request.Action != "get_command_status" &&
                    request.Action != "list_ships" && request.Action != "select_ship")
                {
                    object status;
                    _lastOperation = request.Action + " #" + BridgeWire.Number(request.Number) + " · " +
                        (answer.Error ? (string)answer.Data["code"] :
                        answer.Data.TryGetValue("status", out status) && status is string ? (string)status : "read");
                }
            }

            if (request.Action == "select_ship" && !answer.Error && !MatchesSelection(request))
            {
                _selectionReceipt = new Receipt { Request = request, Answer = answer };
                SelectionAwaitingResult(now);
                return;
            }
            if (BridgeWire.WriteResult(request, answer))
            {
                _lastAcknowledged = request.Original;
                _lastWriteFailed = "";
            }
            else
                _lastWriteFailed = request.Original;
        }

        private BridgeAnswer AnswerNew(BridgeEnvelope request, long now)
        {
            if (request.Expires <= now || request.Expires - now > RequestDuration)
                return BridgeAnswer.Failure("expired", "The request deadline has expired or is outside the permitted window.");
            try
            {
                return BridgeAnswer.Success(Dispatch(request, now));
            }
            catch (ShipCommandException error)
            {
                return BridgeAnswer.Failure(error.Code, error.Message);
            }
            catch (Exception error)
            {
                LogBridgeError("Request evaluation", error);
                return BridgeAnswer.Failure("game_error", "The game could not evaluate this request.");
            }
        }

        private BridgeAnswer RepeatReceipt(BridgeEnvelope request, Receipt receipt, long now)
        {
            if (receipt.Request.Original != request.Original)
                return BridgeAnswer.Failure("request_id_conflict", "This request ID was already used with other contents.");
            if (receipt.Answer == null)
                return request.Original == _lastWriteFailed ? AnswerNew(request, now) :
                    BridgeAnswer.Failure("read_retry_requires_fresh_id",
                        "Send a new read request so the game can recheck current block access.");
            if (receipt.Answer.Error)
                return receipt.Answer;
            Command command;
            return _commands.TryGetValue(request.Number, out command) &&
                _ship.CanObserveCommand(command.Operation, _scope)
                ? receipt.Answer
                : BridgeAnswer.Failure("command_unavailable", "The game cannot disclose the recorded command observation.");
        }

        private Dictionary<string, object> Dispatch(BridgeEnvelope request, long now)
        {
            if (request.Action == "list_ships")
            {
                if (request.Arguments.Count != 0)
                    throw new ShipCommandException("invalid_arguments", "This action has no arguments.");
                return ListShips();
            }
            if (request.Action == "select_ship")
                return SelectShip(request.Arguments, now);
            if (_active == null)
                throw new ShipCommandException("no_selection", "Select an enabled ship or station first.");
            if (!CheckActive(now) || !MatchesSelection(request))
                throw new ShipCommandException("selection_changed", "The selected interface or its scope changed.");
            switch (request.Action)
            {
                case "get_ship_status":
                    if (request.Arguments.Count != 0)
                        throw new ShipCommandException("invalid_arguments", "This action has no arguments.");
                    return Status();
                case "list_blocks":
                case "get_block":
                case "list_inventory":
                case "get_production_queue":
                case "get_block_controls":
                case "read_program":
                    return _ship.Read(request.Action, request.Arguments, _scope);
                case "get_command_status":
                    return CommandStatus(request.Arguments);
                case "set_property":
                case "apply_action":
                case "stage_text":
                case "write_text":
                case "run_program":
                case "queue_components":
                case "transfer_items":
                    return RunCommand(request);
                default:
                    throw new ShipCommandException("unsupported_action", "This action is outside the ship interface.");
            }
        }

        private Dictionary<string, object> CommandStatus(Dictionary<string, object> args)
        {
            object value;
            if (args.Count != 1 || !args.TryGetValue("command_id", out value) || !(value is string))
                throw new ShipCommandException("invalid_arguments", "Supply the command ID as a decimal string.");
            long number;
            try
            {
                number = BridgeWire.ParsePositive((string)value);
            }
            catch (FormatException)
            {
                throw new ShipCommandException("invalid_arguments", "Supply the command ID as a decimal string.");
            }
            Command command;
            return _commands.TryGetValue(number, out command) && _ship.CanObserveCommand(command.Operation, _scope)
                ? command.Result
                : new Dictionary<string, object>
                {
                    { "command_id", value },
                    { "status", "unknown" },
                    { "message", "The game has no recent observation for this command." }
                };
        }

        private Dictionary<string, object> RunCommand(BridgeEnvelope request)
        {
            if (request.Action == "transfer_items" && !ShipData.CargoTransfersValidated)
                throw new ShipCommandException("capability_unavailable", "Cargo transfers have not passed runtime validation.");
            var operation = _ship.Prepare(request.Action, request.Arguments, _scope);
            var now = BridgeWire.Now();
            if (now < _lastClock || !ContactIsFresh(now) || request.Expires <= now)
                throw new ShipCommandException("expired", "The interface contact or request deadline expired.");
            if (!CheckActive(now) || !MatchesSelection(request))
                throw new ShipCommandException("selection_changed", "The selected interface or its scope changed before dispatch.");
            Dictionary<string, object> result;
            try
            {
                result = _ship.Execute(operation, _scope);
            }
            catch (ShipCommandException error)
            {
                // Execute raises these only from its checks before it changes anything in the game.
                result = new Dictionary<string, object>
                {
                    { "status", "rejected" },
                    { "reason", error.Code },
                    { "message", error.Message }
                };
            }
            catch (Exception error)
            {
                LogBridgeError("Command observation", error);
                result = new Dictionary<string, object>
                {
                    { "status", "unknown" },
                    { "message", "The game could not verify the outcome. Inspect the equipment before issuing another command." }
                };
            }
            result["command_id"] = BridgeWire.Number(request.Number);
            if (_commandOrder.Count == CommandHistoryLimit)
                _commands.Remove(_commandOrder.Dequeue());
            _commands.Add(request.Number, new Command { Operation = operation, Result = result });
            _commandOrder.Enqueue(request.Number);
            return result;
        }

        private Dictionary<string, object> Status()
        {
            return _ship.Read("get_ship_status", new Dictionary<string, object>(), _scope);
        }

        private void Publish(long now)
        {
            _nextSample = now + SampleInterval;
            Dictionary<string, object> data;
            try
            {
                data = _client.Length == 0 || _active == null ? new Dictionary<string, object>() : Status();
            }
            catch (ShipCommandException error)
            {
                data = new Dictionary<string, object> { { "code", error.Code }, { "message", error.Message } };
            }
            var available = HasAvailableInterface();
            if (!available && _client.Length > 0)
            {
                ResetConnection(now);
                data.Clear();
            }
            PublishState(now, available, data);
            RefreshPanel();
        }

        private void PublishState(long now, bool available, Dictionary<string, object> data)
        {
            BridgeWire.WriteState(_session, ActiveId(), _revision, _client, ++_stateSequence,
                _tick, now, _active == null ? "off" : "on", available, data);
        }

        private void ResetConnection(long now)
        {
            if (_active != null)
                SetActive(null, now);
            _session = Guid.NewGuid().ToString("N");
            _client = "";
            _contactSequence = _lastContact = _contactExpiry = _requestFloor = 0;
            _selectionReceipt = null;
            ResetReceipts();
            _nextPoll = _nextSample = now;
        }

        private void ResetReceipts(bool keepCommands = false)
        {
            _lastAcknowledged = _lastWriteFailed = "";
            _receipts.Clear();
            _receiptOrder.Clear();
            if (keepCommands)
                return;
            _commands.Clear();
            _commandOrder.Clear();
        }
    }
}

using System;
using System.Collections.Generic;
using System.IO;

namespace Sandbox.ModAPI
{
    // Test double for the game-managed storage API. The linked codec remains unchanged.
    internal static class MyAPIGateway
    {
        internal static FixtureStorage Utilities;
    }

    internal sealed class FixtureStorage
    {
        private readonly string _directory;

        internal FixtureStorage(string directory)
        {
            _directory = directory;
        }

        public bool FileExistsInLocalStorage(string name, Type scope)
        {
            return File.Exists(Path.Combine(_directory, name));
        }

        public TextReader ReadFileInLocalStorage(string name, Type scope)
        {
            return File.OpenText(Path.Combine(_directory, name));
        }

        public TextWriter WriteFileInLocalStorage(string name, Type scope)
        {
            return File.CreateText(Path.Combine(_directory, name));
        }
    }
}

namespace SEShipMcp
{
    internal sealed class ShipBridge { }

    internal sealed class BridgeAnswer
    {
        internal bool Error;
        internal Dictionary<string, object> Data;
    }

    internal static class Program
    {
        private const string Session = "ca000000000000000000000000000001";
        private const string ShipId = "819900000007000001";
        private const string StationId = "819900000007000002";
        private const long FirstRevision = 7;
        private const string ShipName = "R&D <display> \"lamp\" \u0153 \U0001F680";
        private const string StationName = "Refinery Station";

        private static int Main(string[] args)
        {
            Sandbox.ModAPI.MyAPIGateway.Utilities = new Sandbox.ModAPI.FixtureStorage(args[1]);
            try
            {
                switch (args[0])
                {
                    case "unavailable":
                        Publish("0", FirstRevision, "", 1, false);
                        break;
                    case "advertise":
                        Publish("0", FirstRevision, "", 1);
                        break;
                    case "connect":
                        var contact = BridgeWire.Read(true);
                        Require(IsCurrent(contact) && contact.Interface == null && contact.Revision == 0);
                        Publish("0", FirstRevision, contact.Client, 2);
                        break;
                    case "list":
                        ListShips();
                        break;
                    case "answer-selection":
                        Select(args[2], false);
                        break;
                    case "publish-selection":
                        Select(args[2], true);
                        break;
                    case "answer-lights":
                        AnswerLights();
                        break;
                    case "answer-queue":
                        AnswerQueue();
                        break;
                    case "check-contact-rejection":
                        Require(BridgeWire.Read(true) == null);
                        break;
                    case "check-rejection":
                        Require(BridgeWire.Read(false) == null);
                        break;
                    default:
                        throw new ArgumentException("Unexpected wire fixture operation.");
                }
                return 0;
            }
            catch (Exception error)
            {
                Console.Error.WriteLine(error);
                return 1;
            }
        }

        private static bool IsCurrent(BridgeEnvelope envelope)
        {
            return envelope != null && envelope.Session == Session && envelope.Expires > BridgeWire.Now();
        }

        private static void Publish(string id, long revision, string client, long sequence, bool available = true)
        {
            var data = new Dictionary<string, object>();
            var access = "off";
            if (id == ShipId)
            {
                data.Add("name", ShipName);
                access = "on";
            }
            else if (id == StationId)
            {
                data.Add("name", StationName);
                access = "on";
            }
            Require(BridgeWire.WriteState(Session, id, revision, client, sequence, 15 * sequence,
                BridgeWire.Now(), access, available, data));
        }

        private static void ListShips()
        {
            var request = BridgeWire.Read(false);
            Require(IsCurrent(request) && request.Action == "list_ships" && request.Interface == "0" &&
                request.Revision == FirstRevision && request.Arguments.Count == 0);
            var ships = new[]
            {
                Listing(ShipId, "2001", ShipName, false),
                Listing(StationId, "2002", StationName, true)
            };
            Reply(request, new Dictionary<string, object> { { "ships", ships }, { "selection_revision", request.Revision } });
        }

        private static Dictionary<string, object> Listing(string id, string grid, string name, bool station)
        {
            return new Dictionary<string, object>
            {
                { "interface_id", id }, { "grid_id", grid }, { "name", name }, { "static", station },
                { "ship_or_station", station ? "station" : "ship" }, { "access", "on" }, { "current", false }
            };
        }

        private static void Select(string target, bool publish)
        {
            var request = BridgeWire.Read(false);
            Require(target == ShipId || target == StationId);
            var oldId = target == ShipId ? "0" : ShipId;
            var oldRevision = target == ShipId ? FirstRevision : FirstRevision + 1;
            Require(IsCurrent(request) && request.Action == "select_ship" && request.Interface == oldId &&
                request.Revision == oldRevision && request.Arguments.Count == 2 &&
                (string)request.Arguments["interface_id"] == target &&
                (long)request.Arguments["selection_revision"] == oldRevision);
            if (publish)
                Publish(target, oldRevision + 1, request.Client, oldRevision - FirstRevision + 3);
            else
                Reply(request, new Dictionary<string, object>
                {
                    { "interface_id", target }, { "selection_revision", oldRevision + 1 }
                });
        }

        private static void AnswerLights()
        {
            var request = ReadStationAction("set_property");
            var blocks = request.Arguments["block_ids"] as List<string>;
            Require(blocks != null && blocks.Count == 2 && blocks[0] == "9223372036854775807" && blocks[1] == "-1");
            Require((string)request.Arguments["property"] == "enabled" && (bool)request.Arguments["value"]);
            var targets = new List<Dictionary<string, object>>();
            foreach (var id in blocks)
            {
                targets.Add(new Dictionary<string, object>
                {
                    { "block_id", id }, { "enabled", true }, { "working", true }, { "status", "completed" }
                });
            }
            Reply(request, new Dictionary<string, object>
            {
                { "command_id", BridgeWire.Number(request.Number) },
                { "status", "completed" }, { "requested_enabled", true }, { "targets", targets }
            });
        }

        private static void AnswerQueue()
        {
            var request = ReadStationAction("queue_components");
            Require((string)request.Arguments["assembler_id"] == "456" &&
                (string)request.Arguments["component"] == "SteelPlate" && (long)request.Arguments["quantity"] == 20);
            Reply(request, new Dictionary<string, object>
            {
                { "command_id", BridgeWire.Number(request.Number) }, { "status", "accepted" }, { "requested_units", 20 },
                { "assembler_id", "456" }, { "blueprint", "MyObjectBuilder_BlueprintDefinition/SteelPlate" },
                { "run_count", 20 }, { "activity", "active" }, { "queue_observation", "appended" }, { "delivery", "unverified" }
            });
        }

        private static BridgeEnvelope ReadStationAction(string action)
        {
            var request = BridgeWire.Read(false);
            Require(IsCurrent(request) && request.Action == action && request.Interface == StationId &&
                request.Revision == FirstRevision + 2 && (long)request.Arguments["selection_revision"] == request.Revision);
            return request;
        }

        private static void Reply(BridgeEnvelope request, Dictionary<string, object> data)
        {
            Require(BridgeWire.WriteResult(request, new BridgeAnswer { Error = false, Data = data }));
        }

        private static void Require(bool expected)
        {
            if (!expected)
                throw new InvalidOperationException("The game codec did not accept or emit the expected fixture.");
        }
    }
}

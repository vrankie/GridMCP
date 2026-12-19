using System;
using System.Collections.Generic;
using System.Globalization;
using System.Text;
using Sandbox.ModAPI;
using Sandbox.ModAPI.Ingame;
using Sandbox.ModAPI.Interfaces;
using Sandbox.ModAPI.Interfaces.Terminal;
using VRage;
using VRage.Collections;
using VRage.ModAPI;
using VRageMath;
using IMyFunctionalBlock = Sandbox.ModAPI.IMyFunctionalBlock;
using IMyProgrammableBlock = Sandbox.ModAPI.IMyProgrammableBlock;
using IMyTerminalBlock = Sandbox.ModAPI.IMyTerminalBlock;

namespace SEShipMcp
{
    // Full terminal control, like a programmable block: every terminal property and action of the
    // accessible blocks in the selected grids, plus writing, compiling and running programmable block scripts.
    internal sealed partial class ShipData
    {
        private const int MaxTargets = 10;
        private const int MaxControls = 256;
        private const int ProgramLimit = 100000;
        private const int CustomDataLimit = 64000;
        private const int ChunkLimit = 16000;
        private const int MaxParts = 64;
        private const int MaxUploads = 4;
        private const int OutputLimit = 8000;
        private const int ValueLimit = 4000;
        private const int ArgumentTextLimit = 4096;
        private readonly Dictionary<string, Upload> uploads = new Dictionary<string, Upload>(StringComparer.Ordinal);
        private readonly Queue<string> uploadOrder = new Queue<string>();

        private sealed class Upload
        {
            public string[] Parts;
        }

        private sealed class ControlTarget
        {
            public string Id;
            public IMyTerminalBlock Block;
        }

        private sealed class PropertyOrder
        {
            public string Property;
            public string Type;
            public object Value;
            public readonly List<ControlTarget> Targets = new List<ControlTarget>();
        }

        private sealed class ActionOrder
        {
            public string Action;
            public List<TerminalActionParameter> Parameters;
            public readonly List<ControlTarget> Targets = new List<ControlTarget>();
        }

        private sealed class StageOrder
        {
            public string UploadId;
            public int Part;
            public int Parts;
            public string Text;
        }

        private sealed class TextOrder
        {
            public ControlTarget Target;
            public string Field;
            public string UploadId;
            public int Parts;
            public int Length;
        }

        private sealed class RunOrder
        {
            public ControlTarget Target;
            public string Argument;
        }

        private void ClearUploads()
        {
            uploads.Clear();
            uploadOrder.Clear();
        }

        private static bool ScriptsEnabled()
        {
            var session = MyAPIGateway.Session;
            return session != null && session.SessionSettings != null && session.SessionSettings.EnableIngameScripts;
        }

        // ---- Reads ----------------------------------------------------------------------------------------

        private Dictionary<string, object> BlockControls(BlockEntry entry, ShipScope scope)
        {
            var terminal = Terminal(entry);
            var properties = new List<ITerminalProperty>();
            terminal.GetProperties(properties);
            var rows = new List<object>();
            foreach (var property in properties)
            {
                if (rows.Count >= MaxControls)
                    break;
                rows.Add(PropertyRow(property, terminal));
            }
            var actions = new List<ITerminalAction>();
            terminal.GetActions(actions);
            var actionRows = new List<object>();
            foreach (var action in actions)
            {
                if (actionRows.Count >= MaxControls)
                    break;
                var row = Data("id", action.Id, "name", Text(action.Name == null ? "" : action.Name.ToString()),
                    "enabled", action.IsEnabled(terminal));
                int parameters = ActionParameterCount(action);
                if (parameters > 0)
                    row["parameters"] = parameters;
                actionRows.Add(row);
            }
            return Data("block_id", entry.Id, "name", Text(terminal.CustomName), "properties", rows, "actions", actionRows,
                "truncated", properties.Count > rows.Count || actions.Count > actionRows.Count,
                "selection_revision", scope.Revision, "simulation_tick", scope.Tick);
        }

        // Each part is read on its own, so a control that cannot report its range still reports its value.
        private static Dictionary<string, object> PropertyRow(ITerminalProperty property, IMyTerminalBlock terminal)
        {
            var row = Data("id", property.Id, "type", property.TypeName);
            try
            {
                switch (property.TypeName)
                {
                    case "Boolean":
                        row["value"] = property.As<bool>().GetValue(terminal);
                        break;
                    case "Single":
                        var number = property.As<float>();
                        row["value"] = number.GetValue(terminal);
                        AddRange(row, () => number.GetMinimum(terminal), () => number.GetMaximum(terminal),
                            () => number.GetDefaultValue(terminal));
                        // A slider takes any value in its range; the game clamps values outside it.
                        row["step"] = 0;
                        break;
                    case "Int64":
                        var integer = property.As<long>();
                        row["value"] = integer.GetValue(terminal);
                        var options = ComboOptions(property);
                        if (options != null)
                            row["options"] = options;
                        else
                            AddRange(row, () => integer.GetMinimum(terminal), () => integer.GetMaximum(terminal),
                                () => integer.GetDefaultValue(terminal));
                        row["step"] = 1;
                        break;
                    case "Color":
                        row["value"] = ColorText(property.As<Color>().GetValue(terminal));
                        break;
                    case "StringBuilder":
                        var text = property.As<StringBuilder>().GetValue(terminal);
                        row["value"] = LongText(text == null ? "" : text.ToString(), ValueLimit);
                        break;
                    default:
                        row["settable"] = false;
                        break;
                }
            }
            catch (Exception)
            {
                row["value_available"] = false;
            }
            return row;
        }

        private static void AddRange<T>(Dictionary<string, object> row, Func<T> minimum, Func<T> maximum, Func<T> fallback)
        {
            try
            {
                row["minimum"] = minimum();
                row["maximum"] = maximum();
            }
            catch (Exception)
            {
                row.Remove("minimum");
                row["range_available"] = false;
            }
            try
            {
                row["default"] = fallback();
            }
            catch (Exception)
            {
            }
        }

        // The values of a terminal drop-down list, such as a text panel's font or a connector's mode.
        private static List<object> ComboOptions(ITerminalProperty property)
        {
            var combo = property as IMyTerminalControlCombobox;
            if (combo == null || combo.ComboBoxContent == null)
                return null;
            try
            {
                var items = new List<MyTerminalControlComboBoxItem>();
                combo.ComboBoxContent(items);
                var options = new List<object>();
                foreach (var item in items)
                {
                    if (options.Count >= 64)
                        break;
                    options.Add(Data("value", item.Key, "label", Text(MyTexts.GetString(item.Value))));
                }
                return options.Count > 0 ? options : null;
            }
            catch (Exception)
            {
                return null;
            }
        }

        // Actions such as SetRadius, SetColor or SetHudText take values; the game lists one placeholder per value.
        private static int ActionParameterCount(ITerminalAction action)
        {
            var definition = action as IMyTerminalAction;
            try
            {
                return definition == null || definition.ParameterDefinitions == null ? 0 : definition.ParameterDefinitions.Count;
            }
            catch (Exception)
            {
                return 0;
            }
        }

        private Dictionary<string, object> ReadProgram(BlockEntry entry, ShipScope scope)
        {
            var program = Program(entry);
            return Data("block_id", entry.Id, "name", Text(program.CustomName), "enabled", program.Enabled,
                "functional", program.IsFunctional, "working", program.IsWorking, "running", program.IsRunning,
                "scripts_enabled", ScriptsEnabled(), "compile_errors", program.HasCompileErrors,
                "code", program.ProgramData ?? "", "custom_data", program.CustomData ?? "",
                "storage", LongText(program.StorageData, OutputLimit),
                "detailed_info", LongText(program.DetailedInfo, OutputLimit),
                "selection_revision", scope.Revision, "simulation_tick", scope.Tick);
        }

        // Custom data of any terminal block, whatever its type: no programmable block is involved.
        private Dictionary<string, object> ReadCustomData(BlockEntry entry, ShipScope scope)
        {
            var terminal = Terminal(entry);
            var text = terminal.CustomData ?? "";
            bool truncated = text.Length > CustomDataLimit;
            return Data("block_id", entry.Id, "name", Text(terminal.CustomName),
                "custom_data", truncated ? text.Substring(0, CustomDataLimit) : text, "length", text.Length,
                "truncated", truncated, "selection_revision", scope.Revision, "simulation_tick", scope.Tick);
        }

        // ---- Preparation (checks only; nothing in the game changes) --------------------------------------

        private ShipOperation PrepareProperty(Dictionary<string, object> args, ShipScope scope)
        {
            CheckArgs(args, "block_ids", "property", "value", "selection_revision");
            string property = ReadString(args, "property", 64);
            if (property == "enabled")
                property = "OnOff";
            object raw;
            if (!args.TryGetValue("value", out raw))
                throw Error("invalid_arguments", "Supply a value.");
            var order = new PropertyOrder { Property = property };
            foreach (var target in ReadTargets(args, scope))
            {
                var terminal = target.Block.GetProperty(property);
                if (terminal == null)
                    throw Error("unsupported_property", "Block " + target.Id + " has no terminal property '" + Text(property) + "'.");
                if (order.Type == null)
                {
                    order.Type = terminal.TypeName;
                    order.Value = ConvertValue(order.Type, raw);
                }
                else if (terminal.TypeName != order.Type)
                    throw Error("unsupported_property", "The targets use different types for this property.");
                order.Targets.Add(target);
            }
            return new ShipOperation { State = order };
        }

        private ShipOperation PrepareAction(Dictionary<string, object> args, ShipScope scope)
        {
            CheckArgs(args, "block_ids", "action", "parameters", "selection_revision");
            var order = new ActionOrder { Action = ReadString(args, "action", 64), Parameters = ReadParameters(args) };
            foreach (var target in ReadTargets(args, scope))
            {
                var action = target.Block.GetActionWithName(order.Action);
                if (action == null)
                    throw Error("unsupported_action", "Block " + target.Id + " has no terminal action '" + Text(order.Action) + "'.");
                int expected = ActionParameterCount(action);
                if (expected > 0 && order.Parameters == null)
                    throw Error("parameter_required", "The action '" + Text(order.Action) + "' needs a value. Pass it in " +
                        "parameters, for example [20] for SetRadius, [255, 128, 0] with number_type 'integer' for " +
                        "SetColor or [\"text\"] for SetHudText. Use run_program to run a script.");
                if (expected == 0 && order.Parameters != null)
                    throw Error("invalid_arguments", "The action '" + Text(order.Action) + "' takes no parameters.");
                order.Targets.Add(target);
            }
            return new ShipOperation { State = order };
        }

        // Typed action values from the adapter: "f:<number>" (Single), "i:<integer>" (Int32), "s:<text>" or "b:true".
        private static List<TerminalActionParameter> ReadParameters(Dictionary<string, object> args)
        {
            object raw;
            if (!args.TryGetValue("parameters", out raw))
                return null;
            var list = raw as IList<string>;
            if (list == null || list.Count == 0 || list.Count > 4)
                throw Error("invalid_arguments", "Provide one to four parameters.");
            var parameters = new List<TerminalActionParameter>();
            foreach (var item in list)
            {
                if (item == null || item.Length < 2 || item[1] != ':' || item.Length > ArgumentTextLimit + 2 || item.IndexOf('\0') >= 0)
                    throw Error("invalid_arguments", "Invalid parameter.");
                string value = item.Substring(2);
                float number;
                int integer;
                switch (item[0])
                {
                    case 'f':
                        if (!float.TryParse(value, NumberStyles.Float, Culture, out number) || float.IsNaN(number) ||
                            float.IsInfinity(number))
                            throw Error("invalid_arguments", "Invalid number parameter.");
                        parameters.Add(TerminalActionParameter.Get(number));
                        break;
                    case 'i':
                        if (!int.TryParse(value, NumberStyles.AllowLeadingSign, Culture, out integer))
                            throw Error("invalid_arguments", "Invalid integer parameter.");
                        parameters.Add(TerminalActionParameter.Get(integer));
                        break;
                    case 's':
                        parameters.Add(TerminalActionParameter.Get(value));
                        break;
                    case 'b':
                        if (value != "true" && value != "false")
                            throw Error("invalid_arguments", "Invalid boolean parameter.");
                        parameters.Add(TerminalActionParameter.Get(value == "true"));
                        break;
                    default:
                        throw Error("invalid_arguments", "Invalid parameter type.");
                }
            }
            return parameters;
        }

        private static ShipOperation PrepareStage(Dictionary<string, object> args)
        {
            CheckArgs(args, "upload_id", "part", "parts", "text", "selection_revision");
            var order = new StageOrder
            {
                UploadId = ReadUploadId(args),
                Part = ReadInt(args, "part", 1, MaxParts),
                Parts = ReadInt(args, "parts", 1, MaxParts),
                Text = ReadLongText(args, "text", ChunkLimit, true)
            };
            if (order.Part > order.Parts)
                throw Error("invalid_arguments", "The part number exceeds the number of parts.");
            return new ShipOperation { State = order };
        }

        private ShipOperation PrepareText(Dictionary<string, object> args, ShipScope scope)
        {
            CheckArgs(args, "block_id", "field", "upload_id", "parts", "length", "selection_revision");
            var order = new TextOrder
            {
                Field = ReadString(args, "field", 16),
                UploadId = ReadUploadId(args),
                Parts = ReadInt(args, "parts", 1, MaxParts),
                Length = ReadInt(args, "length", 0, ProgramLimit)
            };
            var entry = FindBlock(ReadString(args, "block_id", 128), scope);
            if (order.Field == "program")
            {
                Program(entry);
                if (order.Length > ProgramLimit)
                    throw Error("text_too_long", "A script may contain at most 100,000 characters.");
            }
            else if (order.Field == "custom_data")
            {
                Terminal(entry);
                if (order.Length > CustomDataLimit)
                    throw Error("text_too_long", "Custom data may contain at most 64,000 characters.");
            }
            else
                throw Error("invalid_arguments", "The field must be 'program' or 'custom_data'.");
            order.Target = new ControlTarget { Id = entry.Id, Block = Terminal(entry) };
            AssembleUpload(order);
            return new ShipOperation { State = order };
        }

        private ShipOperation PrepareRun(Dictionary<string, object> args, ShipScope scope)
        {
            CheckArgs(args, "block_id", "argument", "selection_revision");
            var entry = FindBlock(ReadString(args, "block_id", 128), scope);
            Program(entry);
            var order = new RunOrder
            {
                Target = new ControlTarget { Id = entry.Id, Block = Terminal(entry) },
                Argument = args.ContainsKey("argument") ? ReadLongText(args, "argument", ArgumentTextLimit, true) : ""
            };
            return new ShipOperation { State = order };
        }

        // ---- Execution (checks first, then one game change, then the observed outcome) -------------------

        private Dictionary<string, object> ExecuteProperty(PropertyOrder order, ShipScope scope)
        {
            foreach (var target in order.Targets)
                VerifyTarget(target, scope);
            var observed = new List<object>();
            int completed = 0, adjusted = 0, rejected = 0;
            foreach (var target in order.Targets)
            {
                try
                {
                    var block = VerifyTarget(target, scope);
                    var property = block.GetProperty(order.Property);
                    if (property == null || property.TypeName != order.Type)
                        throw Error("target_changed", "The property changed before execution.");
                    WriteValue(property, block, order.Type, order.Value);
                    var value = ReadValue(property, block, order.Type);
                    bool exact = SameValue(order.Type, value, order.Value);
                    if (exact)
                        completed++;
                    else
                        adjusted++;
                    observed.Add(Data("block_id", target.Id, "value", value, "status", exact ? "completed" : "adjusted"));
                }
                catch (ShipCommandException error)
                {
                    rejected++;
                    observed.Add(Data("block_id", target.Id, "status", "rejected", "reason", error.Code));
                }
                catch (Exception)
                {
                    adjusted++;
                    observed.Add(Data("block_id", target.Id, "status", "unknown"));
                }
            }
            string status = completed == order.Targets.Count ? "completed" : rejected == order.Targets.Count ? "rejected" :
                completed + adjusted > 0 ? "partial" : "unknown";
            return Data("status", status, "property", order.Property, "type", order.Type,
                "requested_value", Observable(order.Type, order.Value), "targets", observed);
        }

        private Dictionary<string, object> ExecuteAction(ActionOrder order, ShipScope scope)
        {
            foreach (var target in order.Targets)
                VerifyTarget(target, scope);
            var observed = new List<object>();
            int applied = 0, uncertain = 0;
            foreach (var target in order.Targets)
            {
                try
                {
                    var block = VerifyTarget(target, scope);
                    var action = block.GetActionWithName(order.Action);
                    if (action == null)
                        throw Error("target_changed", "The action is no longer available.");
                    if (!action.IsEnabled(block))
                        throw Error("action_disabled", "The game currently disables this action for the block.");
                    if (order.Parameters != null)
                        action.Apply(block, new ListReader<TerminalActionParameter>(order.Parameters));
                    else
                        action.Apply(block);
                    applied++;
                    var row = Data("block_id", target.Id, "status", "applied", "working", block.IsWorking);
                    var functional = block as IMyFunctionalBlock;
                    if (functional != null)
                        row["enabled"] = functional.Enabled;
                    observed.Add(row);
                }
                catch (ShipCommandException error)
                {
                    observed.Add(Data("block_id", target.Id, "status", "rejected", "reason", error.Code));
                }
                catch (Exception)
                {
                    uncertain++;
                    observed.Add(Data("block_id", target.Id, "status", "unknown"));
                }
            }
            string status = applied == order.Targets.Count ? "accepted" : applied > 0 ? "partial" :
                uncertain > 0 ? "unknown" : "rejected";
            var result = Data("status", status, "action", order.Action, "targets", observed,
                "note", "The game applied the action; check the blocks for its effect.");
            if (order.Parameters != null)
                result["parameters"] = order.Parameters.Count;
            return result;
        }

        private Dictionary<string, object> ExecuteStage(StageOrder order)
        {
            Upload upload;
            if (!uploads.TryGetValue(order.UploadId, out upload))
            {
                while (uploadOrder.Count >= MaxUploads)
                    uploads.Remove(uploadOrder.Dequeue());
                upload = new Upload { Parts = new string[order.Parts] };
                uploads.Add(order.UploadId, upload);
                uploadOrder.Enqueue(order.UploadId);
            }
            else if (upload.Parts.Length != order.Parts)
                throw Error("upload_mismatch", "This upload was started with a different number of parts.");
            upload.Parts[order.Part - 1] = order.Text;
            int received = 0;
            foreach (var part in upload.Parts)
                if (part != null)
                    received++;
            return Data("status", "accepted", "upload_id", order.UploadId, "part", order.Part,
                "received_parts", received, "parts", order.Parts);
        }

        private Dictionary<string, object> ExecuteText(TextOrder order, ShipScope scope)
        {
            var block = VerifyTarget(order.Target, scope);
            string text = AssembleUpload(order);
            uploads.Remove(order.UploadId);
            if (order.Field == "custom_data")
            {
                block.CustomData = text;
                bool stored = block.CustomData == text;
                return Data("status", stored ? "completed" : "unknown", "block_id", order.Target.Id, "field", order.Field,
                    "length", text.Length);
            }
            var program = (IMyProgrammableBlock)block;
            program.ProgramData = text;
            program.Recompile();
            bool written = program.ProgramData == text;
            if (text.Trim().Length == 0)
                return Data("status", written ? "completed" : "unknown", "block_id", order.Target.Id, "field", order.Field,
                    "length", text.Length, "cleared", true, "compiled", false, "scripts_enabled", ScriptsEnabled(),
                    "running", program.IsRunning, "detailed_info", LongText(program.DetailedInfo, OutputLimit),
                    "note", "The script was cleared. The block has no script to run until you write a new one.");
            bool compiled = !program.HasCompileErrors;
            return Data("status", written ? "completed" : "unknown", "block_id", order.Target.Id, "field", order.Field,
                "length", text.Length, "compiled", compiled, "scripts_enabled", ScriptsEnabled(),
                "running", program.IsRunning, "detailed_info", LongText(program.DetailedInfo, OutputLimit),
                "note", compiled ? "The script compiled. Run it with run_program." :
                    "The script did not compile. The game shows the compiler messages only in the in-game " +
                    "editor; check the code for syntax and API errors and write it again.");
        }

        private Dictionary<string, object> ExecuteRun(RunOrder order, ShipScope scope)
        {
            var program = (IMyProgrammableBlock)VerifyTarget(order.Target, scope);
            if (!ScriptsEnabled())
                throw Error("scripts_disabled", "This world does not allow in-game scripts. Enable them in the world settings.");
            if (!program.IsFunctional || !program.Enabled)
                throw Error("block_not_working", "The programmable block must be built and switched on.");
            bool ran = program.TryRun(order.Argument);
            return Data("status", ran ? "completed" : "rejected", "block_id", order.Target.Id, "argument", order.Argument,
                "ran", ran, "running", program.IsRunning, "detailed_info", LongText(program.DetailedInfo, OutputLimit));
        }

        // ---- Helpers -------------------------------------------------------------------------------------

        private List<ControlTarget> ReadTargets(Dictionary<string, object> args, ShipScope scope)
        {
            object ids;
            args.TryGetValue("block_ids", out ids);
            var list = ids as IList<string>;
            if (list == null || list.Count == 0 || list.Count > MaxTargets)
                throw Error("invalid_arguments", "Provide one to ten unique block IDs.");
            var seen = new HashSet<string>(StringComparer.Ordinal);
            var targets = new List<ControlTarget>();
            foreach (var id in list)
            {
                if (string.IsNullOrEmpty(id) || id.Length > 128 || !seen.Add(id))
                    throw Error("invalid_arguments", "Provide one to ten unique block IDs.");
                targets.Add(new ControlTarget { Id = id, Block = Terminal(FindBlock(id, scope)) });
            }
            return targets;
        }

        private IMyTerminalBlock VerifyTarget(ControlTarget target, ShipScope scope)
        {
            var block = FindBlock(target.Id, scope).Slim.FatBlock as IMyTerminalBlock;
            if (!ReferenceEquals(block, target.Block))
                throw Error("target_changed", "A target block changed before execution.");
            return block;
        }

        private static IMyTerminalBlock Terminal(BlockEntry entry)
        {
            var terminal = entry.Slim.FatBlock as IMyTerminalBlock;
            if (terminal == null)
                throw Error("unsupported_target", "This block has no terminal controls.");
            return terminal;
        }

        private static IMyProgrammableBlock Program(BlockEntry entry)
        {
            var program = entry.Slim.FatBlock as IMyProgrammableBlock;
            if (program == null)
                throw Error("unsupported_target", "The block is not a programmable block.");
            return program;
        }

        private string AssembleUpload(TextOrder order)
        {
            Upload upload;
            if (!uploads.TryGetValue(order.UploadId, out upload) || upload.Parts.Length != order.Parts)
                throw Error("upload_incomplete", "Stage every part of the text before writing it.");
            var text = new StringBuilder(order.Length);
            foreach (var part in upload.Parts)
            {
                if (part == null)
                    throw Error("upload_incomplete", "Stage every part of the text before writing it.");
                text.Append(part);
            }
            if (text.Length != order.Length)
                throw Error("upload_mismatch", "The staged text length differs from the announced length.");
            return text.ToString();
        }

        private static string ReadUploadId(Dictionary<string, object> args)
        {
            string id = ReadString(args, "upload_id", 32);
            if (id.Length != 32)
                throw Error("invalid_arguments", "Invalid upload_id.");
            foreach (var character in id)
                if (!(character >= '0' && character <= '9' || character >= 'a' && character <= 'f'))
                    throw Error("invalid_arguments", "Invalid upload_id.");
            return id;
        }

        // Multi-line text (code, custom data, LCD text, arguments): tabs and line breaks are allowed.
        private static string ReadLongText(Dictionary<string, object> args, string key, int maxLength, bool allowEmpty)
        {
            object value;
            args.TryGetValue(key, out value);
            var text = value as string;
            if (text == null || (!allowEmpty && text.Length == 0) || text.Length > maxLength || text.IndexOf('\0') >= 0)
                throw Error("invalid_arguments", "Invalid " + key + ".");
            return text;
        }

        private static object ConvertValue(string type, object raw)
        {
            var text = raw as string;
            switch (type)
            {
                case "Boolean":
                    if (raw is bool)
                        return raw;
                    if (text == "true" || text == "false")
                        return text == "true";
                    break;
                case "Single":
                    float number;
                    if (raw is long)
                        return (float)(long)raw;
                    if (text != null && float.TryParse(text, NumberStyles.Float, Culture, out number) &&
                        !float.IsNaN(number) && !float.IsInfinity(number))
                        return number;
                    break;
                case "Int64":
                    long integer;
                    if (raw is long)
                        return raw;
                    if (text != null && long.TryParse(text, NumberStyles.Integer, Culture, out integer))
                        return integer;
                    break;
                case "Color":
                    Color color;
                    if (text != null && TryParseColor(text, out color))
                        return color;
                    break;
                case "StringBuilder":
                    if (text != null && text.Length <= ValueLimit)
                        return text;
                    break;
                default:
                    throw Error("unsupported_property", "Properties of type " + Text(type) + " cannot be set.");
            }
            throw Error("invalid_value", "The value does not match the property type " + type + ".");
        }

        private static void WriteValue(ITerminalProperty property, IMyTerminalBlock block, string type, object value)
        {
            switch (type)
            {
                case "Boolean": property.As<bool>().SetValue(block, (bool)value); break;
                case "Single": property.As<float>().SetValue(block, (float)value); break;
                case "Int64": property.As<long>().SetValue(block, (long)value); break;
                case "Color": property.As<Color>().SetValue(block, (Color)value); break;
                case "StringBuilder": property.As<StringBuilder>().SetValue(block, new StringBuilder((string)value)); break;
            }
        }

        private static float TerminalFloat(IMyTerminalBlock block, string id, float fallback)
        {
            var property = block.GetProperty(id);
            if (property == null || property.TypeName != "Single")
                return fallback;
            return property.As<float>().GetValue(block);
        }

        private static object ReadValue(ITerminalProperty property, IMyTerminalBlock block, string type)
        {
            switch (type)
            {
                case "Boolean": return property.As<bool>().GetValue(block);
                case "Single": return property.As<float>().GetValue(block);
                case "Int64": return property.As<long>().GetValue(block);
                case "Color": return ColorText(property.As<Color>().GetValue(block));
                case "StringBuilder":
                    var text = property.As<StringBuilder>().GetValue(block);
                    return LongText(text == null ? "" : text.ToString(), ValueLimit);
                default: return null;
            }
        }

        private static object Observable(string type, object value)
        {
            return value is Color ? ColorText((Color)value) : value;
        }

        private static bool SameValue(string type, object observed, object requested)
        {
            if (type == "Single")
                return observed is float && Math.Abs((float)observed - (float)requested) <=
                    1e-4f * Math.Max(1f, Math.Abs((float)requested));
            return Equals(observed, Observable(type, requested));
        }

        private static string ColorText(Color color)
        {
            return string.Format(Culture, "#{0:X2}{1:X2}{2:X2}{3:X2}", color.R, color.G, color.B, color.A);
        }

        // Accepts "#RRGGBB", "#RRGGBBAA" or "r,g,b" / "r,g,b,a" with components from 0 to 255.
        private static bool TryParseColor(string text, out Color color)
        {
            color = Color.Black;
            text = text.Trim();
            if (text.StartsWith("#", StringComparison.Ordinal) && (text.Length == 7 || text.Length == 9))
            {
                uint value;
                if (!uint.TryParse(text.Substring(1), NumberStyles.AllowHexSpecifier, Culture, out value))
                    return false;
                if (text.Length == 7)
                    value = (value << 8) | 0xFF;
                color = new Color((int)(value >> 24) & 0xFF, (int)(value >> 16) & 0xFF, (int)(value >> 8) & 0xFF, (int)value & 0xFF);
                return true;
            }
            var parts = text.Split(',');
            if (parts.Length != 3 && parts.Length != 4)
                return false;
            var channels = new int[] { 0, 0, 0, 255 };
            for (int i = 0; i < parts.Length; i++)
                if (!int.TryParse(parts[i].Trim(), NumberStyles.Integer, Culture, out channels[i]) ||
                    channels[i] < 0 || channels[i] > 255)
                    return false;
            color = new Color(channels[0], channels[1], channels[2], channels[3]);
            return true;
        }

        // Like Text, but keeps line breaks and tabs, for script output and multi-line values.
        internal static string LongText(string value, int maxLength)
        {
            if (string.IsNullOrEmpty(value))
                return "";
            int length = Math.Min(maxLength, value.Length);
            var safe = new StringBuilder(length);
            for (int i = 0; i < length; i++)
            {
                char character = value[i];
                if (char.IsHighSurrogate(character) && i + 1 < length && char.IsLowSurrogate(value[i + 1]))
                {
                    safe.Append(character).Append(value[++i]);
                    continue;
                }
                bool layout = character == '\n' || character == '\t';
                int code = character;
                bool displayControl = code == 0x061C || code == 0x200E || code == 0x200F ||
                    (code >= 0x2028 && code <= 0x202E) || (code >= 0x2066 && code <= 0x2069);
                safe.Append(!layout && (char.IsControl(character) || char.IsSurrogate(character) || displayControl)
                    ? ' ' : character);
            }
            return safe.ToString();
        }
    }
}

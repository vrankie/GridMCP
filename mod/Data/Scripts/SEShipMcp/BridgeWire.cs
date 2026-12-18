using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.Text;
using Sandbox.ModAPI;

namespace SEShipMcp
{
    internal sealed class BridgeEnvelope
    {
        internal string Session;
        internal string Interface;
        internal long Revision;
        internal string Client;
        internal long Number;
        internal long Expires;
        internal string Action;
        internal string Original;
        internal Dictionary<string, object> Arguments;
    }

    internal static class BridgeWire
    {
        private const int MessageLimit = 1024 * 1024;
        private const int InputLimit = 16 * 1024;
        private const int ArgumentLimit = 24;
        private const int ArrayLimit = 50;
        private static readonly string[] ContactAttributes =
            { "version", "session", "client", "sequence", "expires" };
        private static readonly string[] RequestAttributes =
            { "version", "session", "interface", "revision", "client", "id", "expires", "action" };
        private static readonly string[] ArgAttributes = { "name", "type" };

        internal static long Now()
        {
            return (DateTime.UtcNow.Ticks - 621355968000000000L) / TimeSpan.TicksPerMillisecond;
        }

        internal static string Number(long number)
        {
            return number.ToString(CultureInfo.InvariantCulture);
        }

        internal static BridgeEnvelope Read(bool contact)
        {
            try
            {
                var name = contact ? "contact.xml" : "request.xml";
                if (!MyAPIGateway.Utilities.FileExistsInLocalStorage(name, typeof(ShipBridge)))
                    return null;

                using (var reader = MyAPIGateway.Utilities.ReadFileInLocalStorage(name, typeof(ShipBridge)))
                {
                    var buffer = new char[InputLimit + 1];
                    var count = reader.ReadBlock(buffer, 0, buffer.Length);
                    if (count > InputLimit)
                        return null;
                    var original = new string(buffer, 0, count);
                    if (Encoding.UTF8.GetByteCount(original) > InputLimit)
                        return null;
                    return Parse(original, contact);
                }
            }
            catch (Exception)
            {
                // A concurrent write may expose only part of the record. The next update rereads it.
                return null;
            }
        }

        internal static BridgeEnvelope Parse(string original, bool contact)
        {
            var input = new WireReader(original);
            var tag = contact ? "contact" : "request";
            input.Need("<" + tag);
            var fields = input.Attributes(contact ? ContactAttributes : RequestAttributes);
            var result = new BridgeEnvelope
            {
                Session = fields["session"],
                Interface = contact ? null : fields["interface"],
                Client = fields["client"],
                Revision = contact ? 0 : ParsePositive(fields["revision"]),
                Number = ParsePositive(fields[contact ? "sequence" : "id"]),
                Expires = ParsePositive(fields["expires"]),
                Original = original
            };
            if (fields["version"] != "3" || !IsToken(result.Session) || !IsToken(result.Client) ||
                !contact && !IsEntityId(result.Interface))
                throw new FormatException();

            if (contact)
            {
                input.Need("/>");
            }
            else
            {
                result.Action = fields["action"];
                if (!IsKey(result.Action))
                    throw new FormatException();
                result.Arguments = new Dictionary<string, object>(StringComparer.Ordinal);
                if (!input.Take("/>"))
                {
                    input.Need(">");
                    input.WhiteSpace();
                    while (input.Take("<arg"))
                    {
                        if (result.Arguments.Count >= ArgumentLimit)
                            throw new FormatException();
                        var arg = input.Attributes(ArgAttributes);
                        var key = arg["name"];
                        if (!IsKey(key) || result.Arguments.ContainsKey(key))
                            throw new FormatException();
                        var closed = input.Take("/>");
                        if (!closed)
                            input.Need(">");
                        result.Arguments.Add(key, ReadArgument(input, arg["type"], closed));
                        if (!closed)
                            input.Need("</arg>");
                        input.WhiteSpace();
                    }
                    input.Need("</request>");
                }
            }
            input.End();
            return result;
        }

        private static object ReadArgument(WireReader input, string type, bool closed)
        {
            if (type == "strings")
            {
                var strings = new List<string>();
                if (!closed)
                {
                    input.WhiteSpace();
                    while (input.Take("<value"))
                    {
                        if (strings.Count >= ArrayLimit)
                            throw new FormatException();
                        input.WhiteSpace();
                        if (input.Take("/>"))
                            strings.Add("");
                        else
                        {
                            input.Need(">");
                            strings.Add(input.Text());
                            input.Need("</value>");
                        }
                        input.WhiteSpace();
                    }
                }
                return strings;
            }

            var text = closed ? "" : input.Text();
            switch (type)
            {
                case "string":
                    return text;
                case "int":
                    long number;
                    if (long.TryParse(text, NumberStyles.AllowLeadingSign, CultureInfo.InvariantCulture, out number) &&
                        Number(number) == text)
                        return number;
                    break;
                case "bool":
                    if (text == "true")
                        return true;
                    if (text == "false")
                        return false;
                    break;
            }
            throw new FormatException();
        }

        internal static long ParsePositive(string text)
        {
            long value;
            if (!IsDigits(text) ||
                !long.TryParse(text, NumberStyles.None, CultureInfo.InvariantCulture, out value) ||
                value < 1 || Number(value) != text)
                throw new FormatException();
            return value;
        }

        private static bool IsEntityId(string text)
        {
            long value;
            return TryEntityId(text, out value);
        }

        internal static bool TryEntityId(string text, out long value)
        {
            return long.TryParse(text, NumberStyles.AllowLeadingSign, CultureInfo.InvariantCulture, out value) &&
                Number(value) == text;
        }

        private static bool IsToken(string text)
        {
            if (text.Length != 32)
                return false;
            foreach (var character in text)
                if ((character < '0' || character > '9') && (character < 'a' || character > 'f'))
                    return false;
            return true;
        }

        private static bool IsDigits(string text)
        {
            if (text.Length == 0)
                return false;
            foreach (var character in text)
                if (character < '0' || character > '9')
                    return false;
            return true;
        }

        private static bool IsKey(string text)
        {
            if (text.Length == 0 || text.Length > 40 || text[0] < 'a' || text[0] > 'z')
                return false;
            foreach (var character in text)
                if ((character < 'a' || character > 'z') && (character < '0' || character > '9') &&
                    character != '_')
                    return false;
            return true;
        }

        internal static bool WriteState(string session, string interfaceId, long revision, string client,
            long sequence, long tick, long sampled, string access, bool available, Dictionary<string, object> data)
        {
            var fields = " sequence=\"" + Number(sequence) + "\" tick=\"" + Number(tick) +
                "\" sampled=\"" + Number(sampled) + "\" paired=\"" + (client.Length == 0 ? "false" : "true") +
                "\" access=\"" + access + "\" available=\"" + (available ? "true" : "false") + "\"";
            return Write(sequence % 2 == 0 ? "state-a.xml" : "state-b.xml", "state",
                Header(session, interfaceId, revision, client) + fields, data);
        }

        internal static bool WriteResult(BridgeEnvelope request, BridgeAnswer answer)
        {
            var fields = " id=\"" + Number(request.Number) + "\" expires=\"" + Number(request.Expires) +
                "\" status=\"" + (answer.Error ? "error" : "ok") + "\"";
            return Write("result.xml", "result",
                Header(request.Session, request.Interface, request.Revision, request.Client) + fields, answer.Data);
        }

        private static string Header(string session, string interfaceId, long revision, string client)
        {
            return " version=\"3\" session=\"" + session + "\" interface=\"" + interfaceId +
                "\" revision=\"" + Number(revision) + "\" client=\"" + client + "\"";
        }

        private static bool Write(string file, string tag, string attributes, Dictionary<string, object> data)
        {
            try
            {
                var payload = new StringBuilder(512);
                JsonValue(payload, data, 0);
                var body = "<" + tag + attributes + "><data>" +
                    payload.ToString().Replace("&", "&amp;").Replace("<", "&lt;").Replace(">", "&gt;") +
                    "</data></" + tag + ">";
                if (body.Length > MessageLimit - 3)
                    return false;
                using (var writer = MyAPIGateway.Utilities.WriteFileInLocalStorage(file, typeof(ShipBridge)))
                    writer.Write(body);
                return true;
            }
            catch (Exception)
            {
                return false;
            }
        }

        private static void JsonValue(StringBuilder output, object value, int depth)
        {
            if (depth > 20 || output.Length > MessageLimit)
                throw new FormatException();
            if (value == null)
                output.Append("null");
            else if (value is string)
                JsonString(output, (string)value);
            else if (value is bool)
                output.Append((bool)value ? "true" : "false");
            else if (value is IDictionary)
            {
                output.Append('{');
                var first = true;
                foreach (DictionaryEntry item in (IDictionary)value)
                {
                    if (!first)
                        output.Append(',');
                    first = false;
                    JsonString(output, (string)item.Key);
                    output.Append(':');
                    JsonValue(output, item.Value, depth + 1);
                }
                output.Append('}');
            }
            else if (value is IEnumerable)
            {
                output.Append('[');
                var first = true;
                foreach (var item in (IEnumerable)value)
                {
                    if (!first)
                        output.Append(',');
                    first = false;
                    JsonValue(output, item, depth + 1);
                }
                output.Append(']');
            }
            else if (value is double)
                JsonDouble(output, (double)value);
            else if (value is float)
                JsonDouble(output, (float)value);
            else if (value is int)
                output.Append(((int)value).ToString(CultureInfo.InvariantCulture));
            else if (value is long)
                output.Append(((long)value).ToString(CultureInfo.InvariantCulture));
            else if (value is uint)
                output.Append(((uint)value).ToString(CultureInfo.InvariantCulture));
            else if (value is ulong)
                output.Append(((ulong)value).ToString(CultureInfo.InvariantCulture));
            else if (value is decimal)
                output.Append(((decimal)value).ToString(CultureInfo.InvariantCulture));
            else
                throw new FormatException();
        }

        private static void JsonDouble(StringBuilder output, double number)
        {
            output.Append(double.IsNaN(number) || double.IsInfinity(number)
                ? "null" : number.ToString("R", CultureInfo.InvariantCulture));
        }

        private static void JsonString(StringBuilder output, string text)
        {
            output.Append('"');
            for (var index = 0; index < text.Length; index++)
            {
                if (output.Length > MessageLimit)
                    throw new FormatException();
                var character = text[index];
                if (char.IsHighSurrogate(character) &&
                    (index + 1 == text.Length || !char.IsLowSurrogate(text[index + 1])) ||
                    char.IsLowSurrogate(character) &&
                    (index == 0 || !char.IsHighSurrogate(text[index - 1])))
                    character = '\uFFFD';
                if (character == '"' || character == '\\')
                    output.Append('\\').Append(character);
                else if (character < 32 || character > 126)
                    output.Append("\\u").Append(((int)character).ToString("x4", CultureInfo.InvariantCulture));
                else
                    output.Append(character);
            }
            output.Append('"');
        }

        // The v1 vocabulary contains neither processing instructions nor declarations. Parsing the
        // small subset here keeps entity resolution and arbitrary XML readers outside the bridge.
        private sealed class WireReader
        {
            private readonly string _text;
            private int _index;

            internal WireReader(string text)
            {
                _text = text;
                if (_text.Length > 0 && _text[0] == '\uFEFF')
                    _index++;
                WhiteSpace();
            }

            internal void Need(string token)
            {
                if (!Take(token))
                    throw new FormatException();
            }

            internal bool Take(string token)
            {
                if (_text.Length - _index < token.Length ||
                    string.CompareOrdinal(_text, _index, token, 0, token.Length) != 0)
                    return false;
                _index += token.Length;
                return true;
            }

            internal void WhiteSpace()
            {
                while (_index < _text.Length && (_text[_index] == ' ' || _text[_index] == '\n' ||
                    _text[_index] == '\r' || _text[_index] == '\t'))
                    _index++;
            }

            internal void End()
            {
                WhiteSpace();
                if (_index != _text.Length)
                    throw new FormatException();
            }

            internal Dictionary<string, string> Attributes(string[] known)
            {
                var attributes = new Dictionary<string, string>(StringComparer.Ordinal);
                for (var i = 0; i < known.Length; i++)
                {
                    var start = _index;
                    WhiteSpace();
                    if (_index == start)
                        throw new FormatException();
                    start = _index;
                    while (_index < _text.Length &&
                        (_text[_index] >= 'a' && _text[_index] <= 'z' || _text[_index] == '_'))
                        _index++;
                    var key = _text.Substring(start, _index - start);
                    if (Array.IndexOf(known, key) < 0 || attributes.ContainsKey(key))
                        throw new FormatException();
                    WhiteSpace();
                    Need("=");
                    WhiteSpace();
                    var doubleQuoted = Take("\"");
                    if (!doubleQuoted)
                        Need("'");
                    var quoted = doubleQuoted ? '"' : '\'';
                    attributes.Add(key, Content(quoted));
                    Need(quoted.ToString());
                }
                WhiteSpace();
                return attributes;
            }

            internal string Text()
            {
                return Content('<');
            }

            private string Content(char stop)
            {
                var builder = new StringBuilder();
                while (_index < _text.Length && _text[_index] != stop)
                {
                    var character = _text[_index++];
                    if (character == '&')
                        AppendEntity(builder);
                    else
                    {
                        if (character == '<' || character < 32 && character != '\t' && character != '\r' &&
                            character != '\n' || character == '\uFFFE' || character == '\uFFFF')
                            throw new FormatException();
                        if (character == ']' && stop == '<' &&
                            _text.Length - _index >= 2 && _text[_index] == ']' && _text[_index + 1] == '>')
                            throw new FormatException();
                        builder.Append(character);
                        if (char.IsSurrogate(character))
                        {
                            if (!char.IsHighSurrogate(character) || _index == _text.Length ||
                                !char.IsLowSurrogate(_text[_index]))
                                throw new FormatException();
                            builder.Append(_text[_index++]);
                        }
                    }
                }
                return builder.ToString();
            }

            private void AppendEntity(StringBuilder output)
            {
                if (Take("amp;"))
                    output.Append('&');
                else if (Take("lt;"))
                    output.Append('<');
                else if (Take("gt;"))
                    output.Append('>');
                else if (Take("quot;"))
                    output.Append('"');
                else if (Take("apos;"))
                    output.Append('\'');
                else
                    throw new FormatException();
            }
        }
    }
}

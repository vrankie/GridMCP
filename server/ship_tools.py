"""MCP tool definitions and matching closed-schema argument validation."""

import re
from dataclasses import dataclass


class InvalidArguments(ValueError):
    """A tool call has an unsupported argument or value."""


ENTITY = {"type": "string", "pattern": r"^-?[1-9][0-9]{0,18}$"}
BLOCK = {"type": "string", "minLength": 1, "maxLength": 128}
TEXT = {"type": "string", "minLength": 1, "maxLength": 96}
CURSOR = {"type": "string", "minLength": 1, "maxLength": 128}
COMMAND = {"type": "string", "pattern": r"^[1-9][0-9]{0,18}$"}
IDENTIFIER = {"type": "string", "pattern": r"^[A-Za-z0-9_./-]{1,128}$"}
INDEX = {"type": "integer", "minimum": 0, "maximum": 31, "default": 0}
PAGE_SIZE = {"type": "integer", "minimum": 1, "maximum": 100, "default": 50}
REVISION = {"type": "integer", "minimum": 1, "maximum": 2**53 - 1}
BOOL = {"type": "boolean"}
CONTROL = {"type": "string", "pattern": r"^[A-Za-z0-9_.-]{1,64}$"}
# Terminal action IDs come from the game and mods, such as the Emotion Controller's
# 'Textures\Models\Emotes\Neutral.dds'. The game checks that the block has the action.
ACTION = {"type": "string", "pattern": r"^\S(?:.{0,62}\S)?$"}
TARGETS = {"type": "array", "items": ENTITY, "minItems": 1, "maxItems": 10, "uniqueItems": True}
# Multi-line text: scripts, custom data, LCD text and arguments may contain line breaks and tabs.
CODE = {"type": "string", "minLength": 0, "maxLength": 100_000, "multiline": True}
CUSTOM_DATA = {"type": "string", "minLength": 0, "maxLength": 64_000, "multiline": True}
ARGUMENT = {"type": "string", "minLength": 0, "maxLength": 4096, "multiline": True, "default": ""}
VALUE = {"type": ["boolean", "number", "string"], "maxLength": 4000, "multiline": True}


@dataclass(frozen=True)
class Tool:
    description: str
    fields: dict
    required: tuple = ()
    mutates_ship: bool = False

    def definition(self, name):
        annotations = {"readOnlyHint": not self.mutates_ship and name != "select_ship", "openWorldHint": False}
        # Clients such as Codex ask for approval unless a tool is read-only or explicitly not destructive.
        # Selecting a ship and adding to an assembler queue only add state; the other changes can overwrite
        # scripts or settings or trigger irreversible actions.
        if name in ("select_ship", "queue_components"):
            annotations["destructiveHint"] = False
        elif self.mutates_ship:
            annotations["destructiveHint"] = True
        return {
            "name": name,
            "description": self.description,
            "inputSchema": {
                "type": "object",
                # "multiline" is an internal validation flag, not part of the published JSON Schema.
                "properties": {
                    field: {key: value for key, value in schema.items() if key != "multiline"}
                    for field, schema in self.fields.items()
                },
                "required": list(self.required),
                "additionalProperties": False,
            },
            "annotations": annotations,
        }

    def validate(self, arguments):
        if not isinstance(arguments, dict):
            raise InvalidArguments("arguments must be an object")
        if arguments.keys() - self.fields.keys():
            raise InvalidArguments("unexpected tool argument")
        for field in self.required:
            if field not in arguments:
                raise InvalidArguments(f"{field} is required")
        values = {}
        for field, value in arguments.items():
            validate_value(field, value, self.fields[field])
            values[field] = value
        if values.get("cursor") is None:
            for field, schema in self.fields.items():
                if "default" in schema:
                    values.setdefault(field, schema["default"])
        return values


def validate_value(field, value, schema):
    expected = {"string": (str,), "integer": (int,), "boolean": (bool,), "array": (list,), "number": (int, float)}
    kinds = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
    if not any(type(value) in expected[kind] for kind in kinds):
        raise InvalidArguments(f"{field} has the wrong type")
    if type(value) is float and (value != value or value in (float("inf"), float("-inf"))):
        raise InvalidArguments(f"{field} must be a finite number")
    if "enum" in schema and value not in schema["enum"]:
        raise InvalidArguments(f"{field} has an unsupported value")
    if isinstance(value, str):
        if not schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", 256):
            raise InvalidArguments(f"{field} has the wrong length")
        layout = (9, 10, 13) if schema.get("multiline") else ()
        if any(ord(character) < 32 and ord(character) not in layout or ord(character) in (127, 0xFFFE, 0xFFFF)
               or 0xD800 <= ord(character) <= 0xDFFF
               for character in value):
            raise InvalidArguments(f"{field} contains an unsupported character")
        if "pattern" in schema and re.fullmatch(schema["pattern"], value) is None:
            raise InvalidArguments(f"{field} has the wrong format")
        if schema is ENTITY and not -(2**63) <= int(value) < 2**63:
            raise InvalidArguments(f"{field} is outside the entity ID range")
        if schema is COMMAND and int(value) >= 2**63:
            raise InvalidArguments(f"{field} is outside the command ID range")
    if type(value) is int and "minimum" in schema and not schema["minimum"] <= value <= schema["maximum"]:
        raise InvalidArguments(f"{field} is outside the supported range")
    if isinstance(value, list):
        if not schema["minItems"] <= len(value) <= schema["maxItems"]:
            raise InvalidArguments(f"{field} has the wrong number of entries")
        for item in value:
            validate_value(field, item, schema["items"])
        if len(set(value)) != len(value):
            raise InvalidArguments(f"{field} contains duplicate targets")


TOOLS = {
    "list_ships": Tool(
        "List only ships and stations with enabled interfaces in the game. "
        "Includes the current selection revision and the interface ID for each available scope.",
        {},
    ),
    "select_ship": Tool(
        "Select a ship or station with an enabled interface by ID. Use the selection revision "
        "from list_ships. This changes the scope used for later reads and supported actions.",
        {"interface_id": ENTITY, "selection_revision": REVISION}, ("interface_id", "selection_revision"),
    ),
    "get_ship_status": Tool(
        "Read the current ship's identity, freshness, selection, permissions, damage, energy and observed motion. "
        "If there is no selection, use list_ships and select_ship.",
        {},
    ),
    "list_blocks": Tool(
        "Search accessible blocks, including armor and unfinished blocks. Use the returned next cursor "
        "with the same filters to continue. Page size defaults to 50.",
        {
            "grid_id": ENTITY, "type": TEXT, "group": TEXT, "name": TEXT, "damaged": BOOL,
            "page_size": PAGE_SIZE, "cursor": CURSOR,
        },
    ),
    "get_block": Tool(
        "Read a block's current state, supported settings and inventory summaries using its returned ID.",
        {"block_id": BLOCK}, ("block_id",),
    ),
    "list_inventory": Tool(
        "Read accessible inventory stacks and exact quantities. Inventory index defaults to zero. "
        "Send the same block ID and inventory index with the returned cursor.",
        {"block_id": BLOCK, "inventory_index": INDEX, "page_size": PAGE_SIZE, "cursor": CURSOR},
        ("block_id",),
    ),
    "get_production_queue": Tool(
        "Read an assembler's current queue and observed production activity.",
        {"assembler_id": ENTITY}, ("assembler_id",),
    ),
    "get_command_status": Tool(
        "Read the game-observed status of a previously submitted command by its command ID.",
        {"command_id": COMMAND}, ("command_id",),
    ),
    "get_block_controls": Tool(
        "List every terminal property of a block with its type, current value and range, and every terminal "
        "action, exactly as the game's terminal offers them. Use the IDs with set_property and apply_action.",
        {"block_id": ENTITY}, ("block_id",),
    ),
    "set_property": Tool(
        "Set any terminal property on one to ten blocks, like the terminal or a programmable block can: "
        "Boolean (true/false), Single (number), Int64 (integer), Color ('#RRGGBB' or 'r,g,b') or "
        "StringBuilder (text). 'enabled' is accepted for the OnOff property. Returns a command ID and the "
        "value the game reports for each block afterwards.",
        {"block_ids": TARGETS, "property": CONTROL, "value": VALUE, "selection_revision": REVISION},
        ("block_ids", "property", "value", "selection_revision"), mutates_ship=True,
    ),
    "apply_action": Tool(
        "Apply a terminal action (an ID from get_block_controls, for example 'OnOff_On', 'Open', 'TriggerNow' "
        "or 'Run') to one to ten blocks. Returns a command ID and whether the game applied it to each block.",
        {"block_ids": TARGETS, "action": ACTION, "selection_revision": REVISION},
        ("block_ids", "action", "selection_revision"), mutates_ship=True,
    ),
    "read_program": Tool(
        "Read a programmable block's script, custom data, Storage string, compile state, running state and "
        "detailed info, which holds the script's Echo output.",
        {"block_id": ENTITY}, ("block_id",),
    ),
    "write_program": Tool(
        "Place a C# in-game script (up to 100,000 characters) in a programmable block and compile it. "
        "Returns compiled true or false; the game does not pass compiler messages to mods, so on failure "
        "check the code against the in-game scripting API. The world must allow in-game scripts to run it.",
        {"block_id": ENTITY, "code": CODE, "selection_revision": REVISION},
        ("block_id", "code", "selection_revision"), mutates_ship=True,
    ),
    "write_custom_data": Tool(
        "Replace a block's custom data (up to 64,000 characters), for example a script's configuration.",
        {"block_id": ENTITY, "text": CUSTOM_DATA, "selection_revision": REVISION},
        ("block_id", "text", "selection_revision"), mutates_ship=True,
    ),
    "run_program": Tool(
        "Run a programmable block's script once with an optional argument, like the terminal's Run button. "
        "Returns whether it ran and its detailed info with the Echo output.",
        {"block_id": ENTITY, "argument": ARGUMENT, "selection_revision": REVISION},
        ("block_id", "selection_revision"), mutates_ship=True,
    ),
    "queue_components": Tool(
        "Append a supported component recipe to an assembler. Returns a command ID and the "
        "queue observation. Use the production queue and inventories to check actual delivery.",
        {
            "assembler_id": ENTITY, "component": IDENTIFIER,
            "quantity": {"type": "integer", "minimum": 1, "maximum": 100_000},
            "selection_revision": REVISION,
        },
        ("assembler_id", "component", "quantity", "selection_revision"), mutates_ship=True,
    ),
}

# Not offered to MCP clients. Cargo transfers stay off until the Survival validation in docs/lokale-test.md has
# passed; only a validation script that builds Bridge(..., experimental=True) can call these.
EXPERIMENTAL_TOOLS = {
    "transfer_items": Tool(
        "Move an exact amount (or, with up_to, at most that amount) of one inventory stack to another inventory "
        "through the conveyor system, using the stack ID, item type and unit from list_inventory. Returns the "
        "requested, attempted and observed amounts.",
        {
            "source_block_id": ENTITY, "source_inventory_index": INDEX,
            "destination_block_id": ENTITY, "destination_inventory_index": INDEX,
            "item_type": {"type": "string", "pattern": r"^MyObjectBuilder_[A-Za-z0-9_]{1,64}/[A-Za-z0-9_.-]{1,96}$"},
            "stack_id": {"type": "string", "pattern": r"^[0-9]{1,10}$"},
            "amount": {"type": "string", "pattern": r"^[0-9]{1,10}(\.[0-9]{1,6})?$"},
            "unit": {"type": "string", "enum": ["kg", "items"]},
            "up_to": BOOL, "selection_revision": REVISION,
        },
        ("source_block_id", "destination_block_id", "item_type", "stack_id", "amount", "unit", "selection_revision"),
        mutates_ship=True,
    ),
}

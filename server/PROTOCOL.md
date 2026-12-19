# Local file transport v3

One game world and one stdio adapter use a dedicated directory created by the game's local storage API. Only the adapter that holds the lock on `adapter.lock` writes contact and request files; it records its client and process ID in `adapter-owner.xml`. An adapter that is called without the lock writes `adapter-claim.xml` (`version`, `client`, `time` in Unix nanoseconds, `pid`). The owner releases the lock when a claim from another client is newer than its own acquisition and no call is in progress, and takes it back only after a claim of its own. The game pairs the new adapter once the previous contact expires. An adapter also exits when the process that started it has exited. After a successful `select_ship` an adapter writes `adapter-selection.xml` (`version`, `interface`, `time`); when the game later starts a new, unselected session (handover, pause, reconnection) an adapter selects that interface again if it is still listed. The game does not read this file. The game owns snapshots and acknowledgements. The adapter owns contact and request files.

| Record | Location | Limit | Update |
| --- | --- | --- | --- |
| State | `state-a.xml`, `state-b.xml` | 1 MiB per file | Alternating complete snapshots, normally one per second |
| Contact | `contact.xml` | 16 KiB | An advancing heartbeat about twice per second |
| Request | `request.xml` | 16 KiB | One request until acknowledged |
| Result | `result.xml` | 1 MiB | Acknowledgement of the current request |

Encode files as UTF-8. A UTF-8 byte order mark is accepted. Version 3 uses a closed XML vocabulary. DTDs, declarations, processing instructions, namespaces, comments and unknown fields are forbidden. State and result embed an XML-escaped JSON object in the single `data` child.

```xml
<state version="3" session="eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee" interface="0" revision="1" sequence="1" tick="60" sampled="1800000000000" paired="false" access="off" client="" available="true"><data>{}</data></state>
```

```xml
<contact version="3" session="eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee" client="cccccccccccccccccccccccccccccccc" sequence="1" expires="1800000003000"/>
```

```xml
<request version="3" session="eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee" interface="0" revision="1" client="cccccccccccccccccccccccccccccccc" id="1" expires="1800000004000" action="select_ship"><arg name="interface_id" type="string">47</arg><arg name="selection_revision" type="int">1</arg></request>
```

```xml
<result version="3" session="eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee" interface="0" revision="1" client="cccccccccccccccccccccccccccccccc" id="1" expires="1800000004000" status="ok"><data>{"interface_id":"47","selection_revision":2}</data></result>
```

- `session` and `client` are 32 lowercase hexadecimal characters. `interface` is a signed 64-bit entity ID carried as decimal text, with `0` for the neutral, unselected scope. Request IDs, sequences and revisions are positive decimal integers. `tick` is a nonnegative simulation tick. `sampled` and `expires` are wall-clock Unix milliseconds. A result repeats the request envelope except for the action.
- `available="true"` means the game has at least one eligible interface switched On. Before the game accepts contact, the state has `paired="false"`, an empty client field, a neutral scope and an empty data object. On connection the snapshot carries the attached adapter's client ID. A selected interface has `access="on"`, and a neutral scope has `access="off"`.
- The game expires contact after three seconds without an advancing heartbeat. The adapter dispatches with a fresh snapshot connected to its client ID and can reconnect to a new world session when an eligible interface is On. A newly connected session starts neutral.
- `list_ships` takes no arguments and returns a `ships` array of eligible enabled interfaces and the current `selection_revision`. `select_ship` takes an `interface_id` string and the current `selection_revision` integer. The game verifies that the target is eligible independently. When switching, the acknowledgement repeats the prior request envelope and reports the new interface and revision in its data. The adapter waits for a snapshot at the acknowledged revision or later before returning scope data. Read acknowledgements require the request's original scope still to be active. A command acknowledgement is returned whenever it matches the request, because it reports an action the game already took; the adapter keeps waiting for it until its acknowledgement deadline when only the revision changes. When the game re-initializes the same interface after a grid change, it keeps its block index and recorded command observations, so `get_command_status` can still report them in the new revision.
- Request arguments are `string`, `int` (signed 64-bit decimal text), `bool` (`true` or `false`) or `strings` (one `value` child per string). `apply_action` may carry `parameters` as `strings` of one to four typed values: `f:` and a decimal number, `i:` and a 32-bit integer, `s:` and text, or `b:true` / `b:false`. Commands are `set_property`, `apply_action`, `stage_text`, `write_text`, `run_program`, `queue_components`, `remove_queue_items` and `transfer_items`; reads are `get_ship_status`, `list_blocks`, `get_block`, `list_inventory`, `get_production_queue`, `list_recipes`, `get_block_controls`, `read_program`, `read_custom_data` and `get_command_status`. Each argument name appears once. The receiver independently validates supported actions and permissions.
- An enabled interface allows supported actions to execute during request processing. Each action has a delivery deadline of up to 30 seconds. The adapter waits up to 2.5 seconds for acknowledgement. A lost acknowledgement pauses the request slot until the result is observed or the scope changes. A matching `get_command_status` request can query an existing command in the current scope.
- String arguments may contain tabs and line breaks. The adapter sends line breaks as LF because XML parsers turn CR LF into LF. Long text travels in parts: `stage_text` (an `upload_id` of 32 lowercase hexadecimal characters, `part`, `parts` up to 64 and `text` up to 16,000 characters) stores one part in the game's memory for the selected scope, and `write_text` (`block_id`, `field` of `program` or `custom_data`, `upload_id`, `parts` and the total `length` in UTF-16 code units) writes the assembled text to the block. The adapter keeps each request record within 16 KiB after XML escaping. A change of scope discards staged parts.
- An error result contains a machine-readable `code` and a user-facing `message`. A command acknowledgement carries a decimal-string `command_id` matching the request ID and the game-observed status. The status can be `accepted`, `completed`, `rejected`, `partial` or `unknown`.

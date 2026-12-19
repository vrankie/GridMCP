"""Versioned file transport for the in-game simulation-thread bridge."""

import json
import os
import re
import stat
import tempfile
import threading
import time
import uuid
import xml.etree.ElementTree as ET
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from ship_tools import ENTITY, TOOLS, InvalidArguments, validate_value


VERSION = "3"
ADAPTER_VERSION = "0.5.0"
MAX_INPUT = 16 * 1024
# Long text (scripts, custom data) travels in parts that each fit a request record after XML escaping.
CHUNK_BYTES = 12_000
TEXT_TOOLS = {"write_program": ("program", "code"), "write_custom_data": ("custom_data", "text")}
MAX_OUTPUT = 1024 * 1024
STALE_MS = 3000
ACK_WAIT_SECONDS = 2.5
HEARTBEAT_SECONDS = 0.5
# Only one adapter may talk to the game. A newer MCP session takes over from an older one when it calls a tool:
# it writes a claim, the owner releases the storage lock, and the game pairs the new adapter once the old
# contact has expired (STALE_MS). A call waits up to HANDOVER_SECONDS for this.
HANDOVER_SECONDS = 10.0
LOCK_FILE = "adapter.lock"
CLAIM_FILE = "adapter-claim.xml"
OWNER_FILE = "adapter-owner.xml"
# The last ship or station selected through any adapter. A new or returning adapter restores it, so a selection
# survives a handover between MCP sessions and a paused world. The game ignores this file.
SELECTION_FILE = "adapter-selection.xml"
CLAIM_FIELDS = frozenset("version client time pid".split())
SELECTION_FIELDS = frozenset("version interface time".split())
RESTORE_SECONDS = 2.5
POLL_SECONDS = 0.06
STATE_FIELDS = frozenset(
    "version session interface revision sequence tick sampled paired access client available".split()
)
RESULT_FIELDS = frozenset("version session interface revision client id expires status".split())
GUID = re.compile(r"[0-9a-f]{32}")
NATURAL = re.compile(r"0|[1-9][0-9]{0,18}")
ERROR_CODE = re.compile(r"[a-z][a-z0-9_]{0,63}")


class BridgeError(Exception):
    def __init__(self, code, message, **details):
        super().__init__(message)
        self.payload = {"code": code, "message": message, **details}


class BadRecord(ValueError):
    pass


class IncompatibleRecord(BadRecord):
    pass


class LegacyConfiguration(ValueError):
    pass


class ClosedXmlTree(ET.TreeBuilder):
    def start_ns(self, prefix, uri):
        raise BadRecord("XML namespaces are outside the transport vocabulary")


def now_ms():
    return time.time_ns() // 1_000_000


def unique_fields(pairs):
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError("duplicate JSON field")
        fields[key] = value
    return fields


def reject_nonfinite(value):
    raise ValueError("nonfinite JSON value")


def json_object(text):
    value = json.loads(text, object_pairs_hook=unique_fields, parse_constant=reject_nonfinite)
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")
    # Verify that escaped Unicode and numeric values can be returned as MCP JSON.
    json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
    return value


def checked_path(path, directory=False):
    """Reject symlinks, junctions and non-regular files in the selected transport path."""
    for parent in reversed(path.parents):
        check_stat(parent.lstat(), directory=True)
    try:
        details = path.lstat()
    except FileNotFoundError:
        if directory:
            raise
        return
    check_stat(details, directory)


def check_stat(details, directory):
    if getattr(details, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise OSError("storage path contains a reparse point")
    correct_type = stat.S_ISDIR if directory else stat.S_ISREG
    if not correct_type(details.st_mode) or (not directory and details.st_nlink != 1):
        raise OSError("storage path contains an unsupported file")


def read_bounded(path, limit):
    checked_path(path)
    with path.open("rb") as stream:
        check_stat(os.fstat(stream.fileno()), directory=False)
        content = stream.read(limit + 1)
    if len(content) > limit:
        raise BadRecord("oversized file record")
    return content


@dataclass(frozen=True)
class Configuration:
    storage_path: Path

    @classmethod
    def read(cls, filename):
        try:
            values = json_object(read_bounded(filename.absolute(), MAX_INPUT).decode("utf-8-sig"))
            if values.keys() & {"interface_id", "pairing_code", "management_tools", "enable_experimental_cargo"}:
                raise LegacyConfiguration()
            if values.keys() - {"storage_path"}:
                raise ValueError("unknown configuration field")
            storage = values["storage_path"]
            if not isinstance(storage, str):
                raise ValueError("storage_path must be an absolute local path")
            storage = Path(storage)
            if (not storage.is_absolute() or ".." in storage.parts
                    or (os.name == "nt" and len(storage.drive) != 2)):
                raise ValueError("storage_path must be an absolute local path")
            return cls(storage)
        except KeyError:
            raise ValueError("configuration is missing a required field") from None
        except (OSError, UnicodeError, RecursionError, BadRecord) as exc:
            raise ValueError("could not read a valid configuration file") from exc


def parse_record(path, tag, fields):
    try:
        raw = read_bounded(path, MAX_OUTPUT).decode("utf-8-sig")
        if "<!" in raw or "<?" in raw:
            raise BadRecord("unsupported XML record")
        root = ET.fromstring(raw, parser=ET.XMLParser(target=ClosedXmlTree()))
        if root.tag != tag:
            raise BadRecord("unexpected XML record type")
        if root.get("version") != VERSION:
            raise IncompatibleRecord("incompatible transport version")
        if root.attrib.keys() != fields:
            raise BadRecord("unexpected record fields")
        if (root.text or "").strip() or len(root) != 1:
            raise BadRecord("unexpected record children")
        data = root[0]
        if data.tag != "data" or data.attrib or len(data) or (data.tail or "").strip():
            raise BadRecord("invalid record payload")
        value = json_object(data.text or "")
        if not GUID.fullmatch(root.get("session")):
            raise BadRecord("invalid session")
        if root.get("interface") != "0":
            validate_value("interface", root.get("interface"), ENTITY)
        number(root.get("revision"), 1, 2**53 - 1)
        return root.attrib, value
    except (ET.ParseError, UnicodeError, InvalidArguments, RecursionError) as exc:
        raise BadRecord("invalid XML or JSON record") from exc


def number(value, lower, upper=2**63 - 1):
    if not NATURAL.fullmatch(value):
        raise BadRecord("invalid numeric field")
    parsed = int(value)
    if not lower <= parsed <= upper:
        raise BadRecord("numeric field outside the supported range")
    return parsed


@dataclass(frozen=True)
class Snapshot:
    session: str
    interface: str
    revision: int
    sequence: int
    tick: int
    sampled: int
    client: str
    access: str
    available: bool
    data: dict

    @classmethod
    def read(cls, path):
        envelope, data = parse_record(path, "state", STATE_FIELDS)
        paired = envelope["paired"]
        client = envelope["client"]
        access = envelope["access"]
        available = envelope["available"]
        selected = envelope["interface"] != "0"
        if (paired == "true" and not GUID.fullmatch(client)
                or paired == "false" and (client or data or selected)
                or paired not in ("true", "false")
                or available not in ("true", "false")
                or selected and (available != "true" or access != "on")
                or not selected and access != "off"):
            raise BadRecord("invalid state access or selection")
        return cls(
            envelope["session"], envelope["interface"], number(envelope["revision"], 1, 2**53 - 1),
            number(envelope["sequence"], 1), number(envelope["tick"], 0),
            number(envelope["sampled"], 1), client, access, available == "true", data,
        )

    @property
    def identity(self):
        return self.session, self.interface, self.revision

    @property
    def age_ms(self):
        return now_ms() - self.sampled

    @property
    def fresh(self):
        return -250 <= self.age_ms < STALE_MS


def escaped_size(text):
    return len(text.encode("utf-8")) + 4 * text.count("<") + 4 * text.count("&") + 3 * text.count(">")


def split_text(text, budget=CHUNK_BYTES):
    """Split text into parts whose XML-escaped UTF-8 size stays within the budget (always at least one part)."""
    parts, current, size = [], [], 0
    for character in text:
        cost = escaped_size(character)
        if current and size + cost > budget:
            parts.append("".join(current))
            current, size = [], 0
        current.append(character)
        size += cost
    parts.append("".join(current))
    return parts


def write_record(path, root):
    content = ET.tostring(root, encoding="utf-8")
    if len(content) > MAX_INPUT:
        raise BadRecord("oversized outgoing record")
    checked_path(path)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".seship-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content)
            stream.flush()
        for attempt in range(6):
            checked_path(path)
            try:
                os.replace(temporary, path)
                break
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.005)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class LockBusy(OSError):
    """Another adapter process holds the storage lock."""


def acquire_lock(path):
    checked_path(path)
    fd = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, "O_BINARY", 0), 0o600)
    try:
        check_stat(os.fstat(fd), directory=False)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise LockBusy(str(error)) from None
    except OSError:
        os.close(fd)
        raise
    return fd


def read_marker(path):
    """Read a claim or owner record written by an adapter; None when absent or invalid."""
    try:
        raw = read_bounded(path, 1024)
        if b"<!" in raw:
            return None
        root = ET.fromstring(raw, parser=ET.XMLParser(target=ClosedXmlTree()))
    except (OSError, ET.ParseError, BadRecord, ValueError):
        return None
    fields = dict(root.attrib)
    if (root.tag not in ("claim", "owner") or set(fields) != CLAIM_FIELDS or fields["version"] != VERSION
            or not GUID.fullmatch(fields["client"]) or not NATURAL.fullmatch(fields["time"])
            or not NATURAL.fullmatch(fields["pid"]) or len(root)):
        return None
    return fields


@dataclass(frozen=True)
class PendingRequest:
    envelope: dict
    selection_target: str | None = None
    mutates_ship: bool = False

    @property
    def command_id(self):
        return self.envelope["id"]

    @property
    def identity(self):
        return self.envelope["session"], self.envelope["interface"], int(self.envelope["revision"])


def read_selection(path):
    """Return the remembered interface ID, or None when absent or invalid."""
    try:
        raw = read_bounded(path, 1024)
        if b"<!" in raw:
            return None
        root = ET.fromstring(raw, parser=ET.XMLParser(target=ClosedXmlTree()))
    except (OSError, ET.ParseError, BadRecord, ValueError):
        return None
    fields = dict(root.attrib)
    if (root.tag != "selection" or set(fields) != SELECTION_FIELDS or fields["version"] != VERSION
            or not NATURAL.fullmatch(fields["time"]) or len(root)):
        return None
    try:
        validate_value("interface", fields["interface"], ENTITY)
    except InvalidArguments:
        return None
    return fields["interface"]


def action_parameters(values, number_type):
    """Encode apply_action values for the game: f: (decimal), i: (integer), s: (text) or b: (boolean)."""
    encoded = []
    for value in values:
        if type(value) is bool:
            encoded.append("b:" + ("true" if value else "false"))
        elif isinstance(value, str):
            encoded.append("s:" + value)
        elif number_type == "integer":
            if value != int(value) or not -(2**31) <= value < 2**31:
                raise BridgeError("invalid_arguments", "With number_type 'integer' every number must be a whole "
                                  "number that fits in 32 bits.")
            encoded.append(f"i:{int(value)}")
        else:
            number = float(value)
            if abs(number) > 3.4e38:
                raise BridgeError("invalid_arguments", "A parameter is outside the range of a decimal number.")
            encoded.append("f:" + repr(number))
    return encoded


class Bridge:
    def __init__(self, config=None):
        self.config = config
        self.tools = TOOLS
        self.client = uuid.uuid4().hex
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._call_lock = threading.Lock()
        self._file_lock = None
        self._owned_since = 0  # time_ns when this adapter took the storage lock
        self._owned_at = None  # monotonic time of the same moment
        self._took_over_at = None  # monotonic time this adapter took the storage over from another one
        self._standby = False  # released to a newer adapter; take the lock again only when called
        self._wants_lock = False
        self._lock_busy = False
        self._thread = None
        self._state = None
        self._retired_sessions = deque(maxlen=32)
        self._incompatible = False
        self._storage_error = False
        self._selection_ack = None
        self._contact_sequence = 0
        self._request_sequence = 0
        self._pending = None
        if self.config:
            self._thread = threading.Thread(target=self._heartbeat, name="ship-heartbeat", daemon=True)
            self._thread.start()

    def close(self):
        self._stop.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join()
        with self._lock:
            fd, self._file_lock = self._file_lock, None
        if fd is not None:
            os.close(fd)

    @property
    def owner(self):
        return self._file_lock is not None

    def _heartbeat(self):
        storage = self.config.storage_path
        next_contact = 0
        while not self._stop.is_set():
            try:
                if self._file_lock is None:
                    self._take_lock(storage)
                elif self._claimed_by_other(storage):
                    self._release(storage)
                self._refresh_state(storage)
                tick = time.monotonic()
                if self._file_lock is not None and tick >= next_contact and self._send_contact(storage):
                    next_contact = tick + HEARTBEAT_SECONDS
            except FileNotFoundError:
                pass
            except OSError:
                with self._lock:
                    self._storage_error = True
            self._stop.wait(POLL_SECONDS)

    def _take_lock(self, storage):
        if self._standby and not self._wants_lock:
            return
        try:
            fd = acquire_lock(storage / LOCK_FILE)
        except LockBusy:
            with self._lock:
                self._lock_busy = True
            return
        with self._lock:
            if self._wants_lock or self._lock_busy:
                self._took_over_at = time.monotonic()
            self._file_lock = fd
            self._owned_since = time.time_ns()
            self._owned_at = time.monotonic()
            self._standby = self._wants_lock = self._lock_busy = False
        try:
            write_record(storage / OWNER_FILE, self._marker("owner"))
        except (OSError, BadRecord):
            pass  # The owner record only improves error messages.

    def _marker(self, tag):
        return ET.Element(tag, version=VERSION, client=self.client, time=str(time.time_ns()), pid=str(os.getpid()))

    def _claimed_by_other(self, storage):
        claim = read_marker(storage / CLAIM_FILE)
        return claim is not None and claim["client"] != self.client and int(claim["time"]) > self._owned_since

    def _release(self, storage):
        # Finish a call in progress first; the newer adapter keeps waiting meanwhile.
        if not self._call_lock.acquire(blocking=False):
            return
        try:
            with self._lock:
                fd, self._file_lock = self._file_lock, None
                self._standby = True
                self._wants_lock = False
                self._state = None
                self._pending = None
                self._selection_ack = None
            os.close(fd)
        finally:
            self._call_lock.release()

    def _claim(self):
        """Ask the adapter that holds the storage to hand it over to this one."""
        with self._lock:
            self._wants_lock = True
        write_record(self.config.storage_path / CLAIM_FILE, self._marker("claim"))

    def holder(self):
        """Describe the adapter that holds the storage, for error messages."""
        owner = read_marker(self.config.storage_path / OWNER_FILE) if self.config else None
        if owner is None or owner["client"] == self.client:
            return {}
        return {"holder_pid": int(owner["pid"])}

    def _refresh_state(self, storage):
        states = []
        incompatible = False
        for name in ("state-a.xml", "state-b.xml"):
            try:
                states.append(Snapshot.read(storage / name))
            except IncompatibleRecord:
                incompatible = True
            except (BadRecord, ValueError, FileNotFoundError, PermissionError):
                pass
        with self._lock:
            self._incompatible = incompatible
            self._storage_error = False
            states = [state for state in states if state.session not in self._retired_sessions]
            if not states:
                return
            wall_time = now_ms()
            best = max(states, key=lambda state: (state.sampled <= wall_time + 250, state.sampled, state.sequence))
            current = self._state
            if current is None:
                self._state = best
            elif best.session == current.session:
                if best.sequence > current.sequence and best.revision >= current.revision:
                    self._state = best
            elif (best.sampled, best.sequence) > (current.sampled, current.sequence) or (
                current.sampled > wall_time + 250 and best.fresh
            ):
                self._retired_sessions.append(current.session)
                self._state = best

    def _send_contact(self, storage):
        with self._lock:
            state = self._state
            if (self._incompatible or state is None or not state.fresh or not state.available
                    or state.client not in ("", self.client)):
                return False
            self._contact_sequence += 1
            contact = ET.Element(
                "contact", version=VERSION, session=state.session, client=self.client,
                sequence=str(self._contact_sequence), expires=str(now_ms() + STALE_MS),
            )
        try:
            write_record(storage / "contact.xml", contact)
        except PermissionError:
            return False  # The game may still have the previous contact record open.
        return True

    def _active(self):
        with self._lock:
            state = self._state
            if self._incompatible:
                raise BridgeError("incompatible_version", "The game bridge uses an incompatible transport version.")
            if self._storage_error:
                raise BridgeError("storage_unavailable", "The configured game storage folder cannot be used.")
            if self.config is not None and self._file_lock is None and (self._lock_busy or self._standby):
                raise BridgeError(
                    "storage_in_use",
                    "Another GridMCP adapter holds the game storage and did not hand it over. It is probably an "
                    "older adapter version or a stuck process from an earlier MCP session: close that session or "
                    "end its Python process (holder_pid, if given), then try again.",
                    **self.holder(),
                )
            if state is None or self.config is None:
                raise BridgeError("offline", "No game world is available through the configured storage.")
            if not state.fresh:
                raise BridgeError(
                    "stale",
                    "The game sends no new data. The world is probably paused (Esc menu) or still loading; "
                    "resume it and try again.",
                )
            if not state.available:
                raise BridgeError("access_denied", "The world has no ship or station with an enabled interface.")
            if state.client != self.client:
                if state.client:
                    raise BridgeError("access_denied", "The game world is connected to another adapter.")
                raise BridgeError("connecting", "Waiting for the game world to acknowledge this adapter.")
            return state

    def call(self, action, arguments):
        tool = self.tools.get(action)
        if tool is None:
            raise BridgeError("unsupported_action", "This operation is unavailable in this adapter.")
        with self._call_lock:
            return self._call(tool, action, arguments)

    def _connect(self):
        """Return the active state, taking the storage over from another adapter and waiting for pairing."""
        deadline = time.monotonic() + HANDOVER_SECONDS
        claimed = False
        while True:
            try:
                return self._active()
            except BridgeError as error:
                code = error.payload["code"]
                message = str(error)
                with self._lock:
                    owner = self._file_lock is not None
                    # The game keeps listing the previous adapter until its contact expires, also when that
                    # adapter stopped normally just before this one took the storage.
                    since = max(filter(None, (self._took_over_at, self._owned_at)), default=None)
                    recently = since is not None and time.monotonic() - since < 2 * STALE_MS / 1000 + 1
                transient = (
                    code == "storage_in_use"
                    or code == "connecting"
                    # Right after a handover the game still lists the previous adapter until its contact expires.
                    or code == "access_denied" and "another adapter" in message and owner and recently
                )
                if not transient or time.monotonic() >= deadline or self.config is None:
                    raise
                if code == "storage_in_use" and not claimed:
                    try:
                        self._claim()
                    except (OSError, BadRecord):
                        raise error from None
                    claimed = True
            time.sleep(POLL_SECONDS)

    def _call(self, tool, action, arguments):
        if self.config is not None and not self.owner:
            try:
                self._claim()  # A released or waiting adapter asks for the storage again.
            except (OSError, BadRecord):
                pass
        state = self._connect()
        self._reconcile(state, action)
        self._require_current_selection(state)
        restored = False
        if state.interface == "0" and action not in ("list_ships", "select_ship"):
            state = self._restore_selection(state)
            restored = state.interface != "0"
        selected = state.interface != "0"
        if action == "get_ship_status":
            return {
                **({"selection_restored": True} if restored else {}),
                **(state.data if selected else {}),
                "status": "online" if selected else "no_selection",
                "interface_id": state.interface, "access": state.access, "adapter_version": ADAPTER_VERSION,
                "selection_revision": state.revision, "sample_tick": state.tick,
                "sample_age_ms": max(state.age_ms, 0),
            }
        selection_action = action == "select_ship"
        if not selected and not selection_action and action != "list_ships":
            raise BridgeError("no_selection", "Choose an authorized ship or station using list_ships and select_ship.")
        if (tool.mutates_ship or selection_action) and arguments["selection_revision"] != state.revision:
            raise BridgeError(
                "selection_changed",
                "The selection revision changed (another selection, a grid change, or the adapter restored the "
                "selection after a pause or session switch). Check interface_id and retry with selection_revision.",
                interface_id=state.interface, selection_revision=state.revision,
            )
        if action in TEXT_TOOLS:
            return self._write_text(state, action, arguments)
        if action == "set_property" and type(arguments["value"]) is float:
            arguments = {**arguments, "value": repr(arguments["value"])}
        if action == "apply_action":
            arguments = dict(arguments)
            number_type = arguments.pop("number_type", "float")
            if "parameters" in arguments:
                arguments["parameters"] = action_parameters(arguments["parameters"], number_type)
        result = self._exchange(state, action, arguments, tool.mutates_ship)
        if selection_action:
            self._remember_selection(result.get("interface_id"))
        return result

    def _remember_selection(self, interface):
        if self.config is None or not isinstance(interface, str):
            return
        try:
            write_record(self.config.storage_path / SELECTION_FILE,
                         ET.Element("selection", version=VERSION, interface=interface, time=str(time.time_ns())))
        except (OSError, BadRecord):
            pass  # Remembering the selection is a convenience; the selection itself succeeded.

    def _restore_selection(self, state):
        """Select the remembered ship again after a new game connection; return the state to use."""
        if self.config is None:
            return state
        interface = read_selection(self.config.storage_path / SELECTION_FILE)
        if interface is None:
            return state
        try:
            catalog = self._exchange(state, "list_ships", {}, False)
            if not any(ship.get("interface_id") == interface for ship in catalog.get("ships", [])):
                return state
            revision = catalog.get("selection_revision")
            if type(revision) is not int:
                return state
            state = self._active()
            if state.interface != "0" or state.revision != revision:
                return state
            self._exchange(state, "select_ship", {"interface_id": interface, "selection_revision": revision}, False)
            deadline = time.monotonic() + RESTORE_SECONDS
            while time.monotonic() < deadline:
                try:
                    self._require_current_selection(self._active())
                    current = self._active()
                    if current.interface == interface:
                        return current
                except BridgeError as error:
                    if error.payload["code"] != "selection_updating":
                        raise
                time.sleep(POLL_SECONDS)
        except BridgeError:
            pass
        return self._active()

    def _write_text(self, state, action, arguments):
        """Stage long text in parts, then let the game write it to the block in one command."""
        field, key = TEXT_TOOLS[action]
        # XML parsers turn CR LF into LF, so send LF line breaks; C# code and custom data read the same.
        text = arguments[key].replace("\r\n", "\n").replace("\r", "\n")
        revision = arguments["selection_revision"]
        upload = uuid.uuid4().hex
        parts = split_text(text)
        for index, part in enumerate(parts, 1):
            if index > 1:
                state = self._active()
                self._reconcile(state, action)
                if state.revision != revision:
                    raise BridgeError("selection_changed", "The selection changed while the text was being sent.")
            staged = self._exchange(state, "stage_text", {
                "upload_id": upload, "part": index, "parts": len(parts), "text": part, "selection_revision": revision,
            }, True)
            if staged.get("status") != "accepted":
                raise BridgeError("upload_failed", "The game did not accept a part of the text.", **staged)
        state = self._active()
        self._reconcile(state, action)
        if state.revision != revision:
            raise BridgeError("selection_changed", "The selection changed while the text was being sent.")
        result = self._exchange(state, "write_text", {
            "block_id": arguments["block_id"], "field": field, "upload_id": upload, "parts": len(parts),
            "length": len(text.encode("utf-16-le")) // 2, "selection_revision": revision,
        }, True)
        return {**result, "parts": len(parts)}

    def _reconcile(self, state, action):
        previous = self._pending
        if previous is None:
            return
        if previous.envelope["session"] == state.session:
            result = self._read_result(self.config.storage_path, previous)
            if result is not None:
                self._record_selection_ack(previous, result)
            elif previous.identity == state.identity:
                if action == "get_ship_status" and previous.selection_target is None:
                    return
                raise self._unknown(previous)
        self._pending = None

    def _record_selection_ack(self, pending, result):
        status, data = result
        if pending.selection_target is not None and status == "ok":
            self._selection_ack = pending.envelope["session"], data["selection_revision"], data["interface_id"]

    def _require_current_selection(self, state):
        if self._selection_ack is None:
            return
        session, revision, interface = self._selection_ack
        if state.session == session and (
            state.revision < revision or state.revision == revision and state.interface != interface
        ):
            raise BridgeError("selection_updating", "Waiting for the game to publish the newly selected scope.")
        self._selection_ack = None

    def _exchange(self, state, action, arguments, mutation):
        storage = self.config.storage_path
        self._request_sequence += 1
        envelope = {
            "version": VERSION, "session": state.session, "interface": state.interface,
            "revision": str(state.revision), "client": self.client, "id": str(self._request_sequence),
            "expires": str(now_ms() + (30_000 if mutation else 4000)),
        }
        request = ET.Element("request", envelope, action=action)
        for name, value in arguments.items():
            kind = {str: "string", bool: "bool", int: "int", list: "strings"}[type(value)]
            argument = ET.SubElement(request, "arg", name=name, type=kind)
            if kind == "strings":
                for item in value:
                    ET.SubElement(argument, "value").text = item
            else:
                argument.text = str(value).lower() if kind == "bool" else str(value)
        self._publish_request(storage, request, state)
        target = arguments["interface_id"] if action == "select_ship" else None
        pending = PendingRequest(envelope, target, mutation)
        self._pending = pending
        deadline = time.monotonic() + ACK_WAIT_SECONDS
        while time.monotonic() < deadline:
            result = self._read_result(storage, pending)
            if result is not None and mutation:
                # A command acknowledgement describes an action the game already took. Return it even if
                # the scope changed in the meantime; withholding it would hide the outcome.
                return self._finish(pending, result)
            try:
                active = self._active()
            except BridgeError:
                break
            if active.session != state.session:
                break
            if target is None and not mutation and active.identity != state.identity:
                break  # A read answer is only returned for the scope it was asked in.
            if result is not None:
                return self._finish(pending, result)
            time.sleep(POLL_SECONDS)
        raise self._unknown(pending)

    def _finish(self, pending, result):
        self._pending = None
        self._record_selection_ack(pending, result)
        status, data = result
        if status == "error":
            raise BridgeError(data["code"], data["message"])
        return data

    @staticmethod
    def _unknown(pending):
        if pending.selection_target is not None:
            return BridgeError(
                "unknown", "The game did not acknowledge selection. Recheck the authorized ship list and status.",
                status="unknown",
            )
        return BridgeError(
            "unknown", "The game did not acknowledge the request. Check its status before taking further action.",
            command_id=pending.command_id, status="unknown",
        )

    def _publish_request(self, storage, request, state):
        for _ in range(4):
            if self._active().identity != state.identity:
                raise BridgeError("selection_changed", "The game selection changed before dispatch.")
            try:
                write_record(storage / "request.xml", request)
                return
            except PermissionError:
                time.sleep(POLL_SECONDS)
            except (BadRecord, OSError):
                break
        raise BridgeError("storage_unavailable", "The request could not be written to game storage.")

    @staticmethod
    def _read_result(storage, pending):
        try:
            envelope, data = parse_record(storage / "result.xml", "result", RESULT_FIELDS)
            if any(envelope[key] != value for key, value in pending.envelope.items()):
                return None
            status = envelope["status"]
            if status == "ok":
                if pending.mutates_ship and (data.get("command_id") != pending.command_id
                        or data.get("status") not in ("accepted", "completed", "rejected", "partial", "unknown")):
                    return None
                if pending.selection_target is not None:
                    revision = data.get("selection_revision")
                    if (data.keys() != {"interface_id", "selection_revision"}
                            or data.get("interface_id") != pending.selection_target or type(revision) is not int
                            or not pending.identity[2] <= revision <= 2**53 - 1
                            or revision == pending.identity[2]
                            and data["interface_id"] != pending.envelope["interface"]):
                        return None
                return status, data
            if (status == "error" and data.keys() == {"code", "message"}
                    and isinstance(data["code"], str) and ERROR_CODE.fullmatch(data["code"])
                    and isinstance(data["message"], str) and len(data["message"]) <= 512):
                return status, data
        except (BadRecord, ValueError, OSError):
            pass
        return None

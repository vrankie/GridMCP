"""Set up your Space Engineers ship companion: its character and the MCP connection to the GridMCP adapter.

    python setup.py

Asks a few questions and writes, in this folder:

    character.md           the companion's name, your name, language, tone, home ship and notes
    MEMORY.md              an empty memory the companion keeps up to date (only if it does not exist yet)
    .mcp.json              the GridMCP server for Claude Code
    .codex/config.toml     the GridMCP server for Codex

Existing files are only replaced after you confirm. Run it again at any time to change the character.
Python 3.10 or later, standard library only.
"""

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TONES = {
    "1": ("calm and dry", "A single well-timed remark is enough; let jokes come from what you experience together."),
    "2": ("cheerful", "Warm and upbeat, encouraging without exaggerating."),
    "3": ("formal military", "Short, precise reports in the style of a ship's officer."),
}
DEFAULTS = {"name": "Companion", "player": "Captain", "language": "English", "tone": "1", "home": "", "notes": ""}


def ask(question, default, answers):
    """Return a prepared answer (for --answers) or ask on the console."""
    if answers is not None:
        return answers.get(question, default)
    shown = f" [{default}]" if default else ""
    reply = input(f"{question}{shown}: ").strip()
    return reply or default


def default_adapter():
    """Guess the adapter folder: an installed GridMCP-adapter, else this repository's server folder."""
    local = Path(os.environ.get("LOCALAPPDATA", "")) if os.name == "nt" else Path.home() / ".local" / "share"
    for candidate in sorted(local.glob("GridMCP-adapter*/**/serve.py"), reverse=True) if local.is_dir() else []:
        return candidate.parent
    for folder in (HERE.parent / "server", HERE.parent):  # the repository, or the adapter release
        if (folder / "serve.py").is_file():
            return folder
    return None


def character(values):
    tone = TONES.get(values["tone"])
    tone_text = f"{tone[0]}. {tone[1]}" if tone else values["tone"]
    home = (f"the ship or station named *{values['home']}*. Choose it at the first call when it is clearly "
            "recognisable.") if values["home"] else "the first ship or station GridMCP lists; ask when there are several."
    return (
        "# Character\n\n"
        f"- **Companion name:** {values['name']}\n"
        f"- **Player:** {values['player']}\n"
        f"- **Language:** {values['language']}. Answer in {values['language']}, also when a voice transcript "
        "contains words from another language.\n"
        f"- **Tone:** {tone_text}\n"
        f"- **Home:** {home}\n"
        f"- **Notes:** {values['notes'] or 'none.'}\n"
    )


def server_entry(python, adapter, config):
    return {"command": str(python), "args": ["-B", str(adapter / "serve.py"), "--config", str(config)]}


def codex(entry):
    quoted = ", ".join("'" + argument.replace("'", "") + "'" for argument in entry["args"])
    return f"[mcp_servers.se_ship]\ncommand = '{entry['command']}'\nargs = [{quoted}]\n"


def write(path, text, confirm):
    if path.exists() and path.read_text(encoding="utf-8") != text and not confirm(f"Replace {path.name}?"):
        print(f"Kept {path}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    print(f"Wrote {path}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--target", type=Path, default=HERE, help="folder to set up (default: this folder)")
    parser.add_argument("--answers", type=Path, help="JSON file with prepared answers, for automation and tests")
    args = parser.parse_args(argv)
    answers = json.loads(args.answers.read_text(encoding="utf-8")) if args.answers else None
    confirm = (lambda _: answers.get("replace", False)) if answers is not None else (
        lambda question: input(f"{question} [y/N]: ").strip().lower() in ("y", "yes", "j", "ja"))

    print("Set up your Space Engineers ship companion. Press Enter to keep the suggestion in brackets.\n")
    values = {
        "name": ask("What should the companion be called", DEFAULTS["name"], answers),
        "player": ask("What should it call you", DEFAULTS["player"], answers),
        "language": ask("Which language should it speak", DEFAULTS["language"], answers),
    }
    if answers is None:
        print("Tone: 1 = calm and dry, 2 = cheerful, 3 = formal military, or describe your own.")
    values["tone"] = ask("Tone", DEFAULTS["tone"], answers)
    values["home"] = ask("Name of the home ship or station (empty: the first one listed)", DEFAULTS["home"], answers)
    values["notes"] = ask("Anything else it should know or never do", DEFAULTS["notes"], answers)

    adapter = default_adapter()
    adapter = Path(ask("Folder of the GridMCP adapter (contains serve.py)", str(adapter or ""), answers))
    if not (adapter / "serve.py").is_file():
        print(f"No serve.py in {adapter}. Download the adapter from https://github.com/vrankie/GridMCP/releases "
              "and run setup again.", file=sys.stderr)
        return 2
    config = Path(ask("Adapter configuration file (gridmcp.json)", str(adapter / "gridmcp.json"), answers))
    if not config.is_file():
        print(f"{config} does not exist yet. Create it as described in the adapter README, then run setup again.",
              file=sys.stderr)
        return 2
    python = Path(ask("Python to run the adapter with", sys.executable, answers))

    target = args.target.resolve()
    entry = server_entry(python, adapter.resolve(), config.resolve())
    write(target / "character.md", character(values), confirm)
    memory = target / "MEMORY.md"
    if not memory.exists():
        write(memory, "# Memory\n\nAgreements, preferences, verified changes in the game and open plans.\n", confirm)
    write(target / ".mcp.json", json.dumps({"mcpServers": {"se_ship": {"type": "stdio", **entry}}}, indent=2) + "\n",
          confirm)
    write(target / ".codex" / "config.toml", codex(entry), confirm)
    print("\nDone. Start Claude Code or Codex in this folder, approve the se_ship server and say hello to "
          f"{values['name']}. Load your world first.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

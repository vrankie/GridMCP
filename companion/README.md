# Ship companion for Space Engineers 1

A ready-made project folder that turns Claude Code or Codex into a robot companion on board your ship. You talk to it in plain language, by text or voice; it reads your ship through [GridMCP](https://github.com/vrankie/GridMCP), answers questions, changes settings and helps you design, build and survive. You choose its name, language, tone and home ship yourself.

## What you need

- Space Engineers 1 with the GridMCP mod, in an offline singleplayer world, and a **Ship Companion Interface** switched **On** on your ship.
- The GridMCP adapter, unpacked and configured as described in its [README](https://github.com/vrankie/GridMCP/blob/master/server/README.md) (`gridmcp.json` with your `storage_path`).
- Python 3.10 or later and Claude Code or Codex.

## Set up

1. Copy this `companion` folder (in the repository, or in the adapter release zip) to a place of your own, for example `Documents\SE Companion`. Keep it separate from the adapter folder.
2. In that folder, run the wizard and answer its questions:

   ```powershell
   python setup.py
   ```

   It asks for the companion's name, what it calls you, its language and tone, your home ship and anything it should know, then for the adapter folder and its `gridmcp.json`. It writes `character.md`, an empty `MEMORY.md`, `.mcp.json` for Claude Code and `.codex/config.toml` for Codex.
3. Load your world, start Claude Code or Codex in the folder and approve the `se_ship` server when asked.
4. Say hello. The companion connects to your home ship by itself.

No wizard? Start the agent in the folder anyway: without `character.md` it asks the same questions in the chat and writes the file itself. Run `python setup.py` again whenever you want to change the character.

## What is in the folder

| File | Purpose |
| --- | --- |
| `AGENTS.md` | How the companion behaves on board, connects through GridMCP and recovers from problems. Codex reads it directly; `CLAUDE.md` points Claude Code to it. |
| `character.md` | Your companion's character, written by the wizard. See `character.example.md`. |
| `MEMORY.md` | What the companion remembers between sessions; it keeps this up to date itself. |
| `setup.py` | The setup wizard; `test_setup.py` checks it. |

`character.md`, `MEMORY.md`, `KNOWN_BUGS.md` and the MCP configuration are yours: `.gitignore` keeps them out of a repository, so you can share your copy of the folder without your personal details.

## Good to know

- Everything the companion reads from your ship, such as block names and LCD text, goes to the model of your MCP client. Switch an interface **Off** to withdraw a grid.
- The companion only acts through GridMCP and asks before anything you did not request. Your MCP client's approval prompts are the last check; see the adapter README for how to configure them.

# SE Ship MCP

A proposed shipboard companion for **Space Engineers 1** on Windows. Inspect your ship, ask what it needs and request ordinary block operations through an agent you control. The first target is local singleplayer with OpenAI Codex (GPT) or Anthropic Claude Code.

**Design stage.** This repository currently contains documentation. There is no released mod, MCP server or skill to install. The examples below describe the intended experience.

## Example requests

- “Which blocks are damaged, and which of them are still under construction?”
- “Queue 20 steel plates on the main assembler and tell me whether production has started.”
- “Move up to 100 kg of ice from Cargo A to Cargo B if the ship’s conveyor system allows it.”

The game handles production and transfers. The companion cannot grant items, repair blocks, fly the ship directly or start an agent. The proposed optional navigation feature hands a destination to installed in-game navigation equipment.

## Set up your agent

**Pending release.** The GitHub source link is not available yet. Do not run setup until this project publishes a verified link.

> Build and configure SE Ship MCP from <verified GitHub source URL> for this project. Start read-only.

The player controls access in the block terminal. Setup belongs in this README. No game button installs software. Ship data returned to your agent may enter its model context.

## Documentation

- [Companion design and acceptance tests](docs/ontwerp.md)
- [Ship systems](docs/spel-en-systemen.md)
- [Building and testing a mod](docs/mod-bouwen-en-testen.md)
- [ModAPI reference](docs/modapi.md)
- [Transport feasibility study](docs/scheepsintegratie.md)

This is an unofficial, non-commercial project for [Space Engineers](https://store.steampowered.com/app/244850/Space_Engineers/) by Keen Software House. The design references game version [1.211.019](https://www.spaceengineersgame.com/space-engineers-hotfix-1-211-019/). Recheck compatibility after updates. Space Engineers 2 uses a different toolchain.

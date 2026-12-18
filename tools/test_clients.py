"""Probe installed MCP clients using local temporary configuration and no model turn."""

import argparse
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from textwrap import dedent

ROOT = Path(__file__).resolve().parent.parent
SERVER_NAME = "se_ship_fixture"
EXPECTED_TOOLS = {
    "get_ship_status", "list_blocks", "get_block", "list_inventory",
    "get_production_queue", "get_command_status", "list_ships", "select_ship",
    "set_property", "queue_components",
}
COMMAND = Path(sys.executable).as_posix()
ARGUMENTS = ["-B", (ROOT / "server" / "serve.py").as_posix()]


def local_environment():
    result = dict(os.environ)
    for key in ("OPENAI_API_KEY", "CODEX_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN",
                "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDECODE"):
        result.pop(key, None)
    return result


def codex_discovery(executable, project):
    codex_config = project / "codex"
    codex_config.mkdir()
    (codex_config / "config.toml").write_text(
        f"check_for_update_on_startup = false\n[mcp_servers.{SERVER_NAME}]\n"
        f"command = {json.dumps(COMMAND)}\nargs = {json.dumps(ARGUMENTS)}\n",
        encoding="utf-8",
    )
    env = dict(local_environment(), CODEX_HOME=str(codex_config))
    with subprocess.Popen(
        [executable, "app-server", "--stdio"], cwd=project, env=env,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8",
    ) as process:
        messages = queue.Queue()

        def read_output():
            for line in process.stdout:
                messages.put(line)
            messages.put(None)

        listener = threading.Thread(target=read_output, daemon=True)
        listener.start()

        def send(message):
            process.stdin.write(json.dumps(message) + "\n")
            process.stdin.flush()

        def response(request_id):
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                line = messages.get(timeout=max(0.01, deadline - time.monotonic()))
                if line is None:
                    raise RuntimeError("Codex App Server stopped before answering")
                value = json.loads(line)
                if value.get("id") == request_id:
                    if "error" in value:
                        raise RuntimeError(value["error"].get("message", "Codex request failed"))
                    return value["result"]
            raise RuntimeError("Codex App Server did not answer in time")

        try:
            send({"id": 1, "method": "initialize", "params": {
                "clientInfo": {"name": SERVER_NAME, "version": "1.0"},
                "capabilities": {"experimentalApi": True},
            }})
            response(1)
            send({"method": "initialized"})
            send({"id": 2, "method": "mcpServerStatus/list", "params": {
                "serverName": SERVER_NAME, "detail": "toolsAndAuthOnly",
            }})
            result = response(2)
        finally:
            process.stdin.close()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            listener.join(timeout=1)

    server = next((entry for entry in result["data"] if entry["name"] == SERVER_NAME), None)
    if server is None:
        raise RuntimeError("Codex did not find the isolated MCP server configuration")
    if server.get("toolsError"):
        raise RuntimeError(server["toolsError"])
    tools = {tool["name"] for tool in server["tools"].values()}
    if tools != EXPECTED_TOOLS:
        raise RuntimeError(f"Codex discovered unexpected tools: {sorted(tools)}")
    return f"initialization and tools/list succeeded ({len(tools)} tools)"


def claude_discovery(executable, project):
    claude_config = project / "claude"
    claude_config.mkdir()
    trace = project / "discovery.jsonl"
    launcher = project / "trace_stdio.py"
    launcher.write_text(
        dedent(f"""\
            import json
            import sys

            sys.path.insert(0, {str(ROOT / 'server')!r})
            import serve

            class TracedServer(serve.Server):
                def handle(self, request):
                    response = super().handle(request)
                    method = request.get("method")
                    entry = {{"method": method}}
                    if method == "tools/list" and response is not None and "result" in response:
                        entry["tools"] = [tool["name"] for tool in response["result"]["tools"]]
                    with open({str(trace)!r}, "a", encoding="utf-8") as log:
                        log.write(json.dumps(entry) + "\\n")
                    return response

            serve.Server = TracedServer
            raise SystemExit(serve.main())
            """),
        encoding="utf-8",
    )
    env = dict(
        local_environment(), CLAUDE_CONFIG_DIR=str(claude_config), DISABLE_TELEMETRY="1",
        DISABLE_AUTOUPDATER="1", DISABLE_ERROR_REPORTING="1", CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
    )
    subprocess.run(
        [executable, "mcp", "add", "--scope", "local", SERVER_NAME, "--", COMMAND, "-B", str(launcher)],
        cwd=project, env=env, capture_output=True, check=True, timeout=15,
    )
    result = subprocess.run(
        [executable, "mcp", "list"], cwd=project, env=env, check=True, capture_output=True,
        encoding="utf-8", errors="replace", timeout=15,
    )
    entry = next((line for line in result.stdout.splitlines() if line.startswith(f"{SERVER_NAME}:")), "")
    if not entry.endswith(" Connected"):
        raise RuntimeError("Claude Code did not report a connected local MCP server")
    discovery = [json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines()]
    methods = {entry["method"] for entry in discovery}
    if not {"initialize", "notifications/initialized", "tools/list"}.issubset(methods):
        raise RuntimeError("Claude Code connected without completing MCP tool discovery")
    tools = {tool for entry in discovery for tool in entry.get("tools", [])}
    if tools != EXPECTED_TOOLS:
        raise RuntimeError(f"Claude Code received unexpected tools: {sorted(tools)}")
    return f"initialization and tools/list succeeded ({len(tools)} tools)"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", choices=("codex", "claude", "both"), default="both")
    args = parser.parse_args()
    failures = 0
    probes = {"codex": codex_discovery, "claude": claude_discovery}
    for name in probes if args.client == "both" else (args.client,):
        try:
            executable = shutil.which(name)
            if executable is None:
                raise RuntimeError("client executable was not found on PATH")
            with tempfile.TemporaryDirectory(prefix="se-ship-client-") as temporary:
                print(f"{name}: {probes[name](executable, Path(temporary))}")
        except (OSError, RuntimeError, subprocess.SubprocessError, queue.Empty) as error:
            failures += 1
            print(f"{name}: {error or 'discovery timed out'}", file=sys.stderr)
    return int(failures != 0)


if __name__ == "__main__":
    raise SystemExit(main())

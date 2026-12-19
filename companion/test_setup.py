import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SETUP = HERE / "setup.py"
# The adapter: server/ in the repository, the parent folder in the adapter release.
ADAPTER = ROOT / "server" if (ROOT / "server" / "serve.py").is_file() else ROOT


class CompanionSetupTests(unittest.TestCase):
    def run_setup(self, target, answers):
        file = target / "answers.json"
        file.write_text(json.dumps(answers), encoding="utf-8")
        return subprocess.run([sys.executable, "-B", str(SETUP), "--target", str(target), "--answers", str(file)],
                              capture_output=True, text=True, timeout=30)

    def test_wizard_writes_character_and_both_client_configurations(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder)
            config = target / "gridmcp.json"
            config.write_text('{"storage_path": "C:/x"}', encoding="utf-8")
            answers = {
                "What should the companion be called": "Vega", "What should it call you": "Sam",
                "Which language should it speak": "Nederlands", "Tone": "2",
                "Name of the home ship or station (empty: the first one listed)": "Horizon",
                "Folder of the GridMCP adapter (contains serve.py)": str(ADAPTER),
                "Adapter configuration file (gridmcp.json)": str(config),
            }
            process = self.run_setup(target, answers)
            self.assertEqual(process.returncode, 0, process.stderr)
            character = (target / "character.md").read_text(encoding="utf-8")
            for expected in ("**Companion name:** Vega", "**Player:** Sam", "Answer in Nederlands", "cheerful", "*Horizon*"):
                self.assertIn(expected, character)
            entry = json.loads((target / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["se_ship"]
            self.assertEqual(entry["args"][1], str((ADAPTER / "serve.py").resolve()))
            self.assertIn("[mcp_servers.se_ship]", (target / ".codex" / "config.toml").read_text(encoding="utf-8"))
            self.assertTrue((target / "MEMORY.md").exists())

            # A second run never replaces the character without confirmation.
            answers["What should the companion be called"] = "Orion"
            self.assertEqual(self.run_setup(target, answers).returncode, 0)
            self.assertIn("Vega", (target / "character.md").read_text(encoding="utf-8"))

    def test_wizard_stops_without_an_adapter(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder)
            process = self.run_setup(target, {"Folder of the GridMCP adapter (contains serve.py)": str(target)})
            self.assertEqual(process.returncode, 2)
            self.assertFalse((target / "character.md").exists())

    def test_template_holds_no_personal_details(self):
        text = " ".join(path.read_text(encoding="utf-8").lower() for path in HERE.glob("*.md"))
        for private in ("corvus", "atlas", "alex", "europa"):
            self.assertNotIn(private, text)


if __name__ == "__main__":
    unittest.main()

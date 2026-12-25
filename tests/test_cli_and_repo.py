import contextlib
import io
import json
import os
import re
import tomllib
import unittest
from unittest import mock

from concord.cli import main
from concord.protocol import parse_record

from tests.helpers import DEMO, ROOT, TempDirTestCase

SECRET_PATTERNS = [
    re.compile(r"mko_tkn_[A-Za-z0-9]{6,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
]


def run_cli(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue(), err.getvalue()


class CLITest(TempDirTestCase):
    def test_compile_drift_guard(self) -> None:
        code, out, _ = run_cli("compile", str(DEMO), "-o", str(self.tmp / "b"))
        self.assertEqual(code, 0)
        self.assertIn("26 memories", out)
        self.assertTrue((self.tmp / "b" / "knowledge" / "00-rulebook.md").is_file())
        code, out, _ = run_cli("drift", str(DEMO), "--strict")
        self.assertEqual(code, 1)
        self.assertIn("6 conflict(s)", out)
        code, out, _ = run_cli("guard", str(DEMO))
        self.assertEqual((code, out.strip()), (0, "concord guard: no violations"))
        code, out, _ = run_cli("guard", str(DEMO), "--checks", str(ROOT / "eval" / "hidden_checks.json"), "--json")
        self.assertEqual(code, 1)
        self.assertEqual({v["rule_id"] for v in json.loads(out)}, {"DEC-0001"})

    def test_push_dry_run_needs_no_key_and_sends_nothing(self) -> None:
        run_cli("compile", str(DEMO), "-o", str(self.tmp / "b"))
        with mock.patch.dict(os.environ, {"MEKO_API_KEY": ""}):
            code, out, _ = run_cli("push", str(self.tmp / "b"), "--datapack-id", "dp-1")
        self.assertEqual(code, 0)
        self.assertIn("memories +26", out)
        self.assertIn("dry run: nothing was sent", out)
        self.assertFalse((self.tmp / "b" / ".concord-push.json").exists())

    def test_apply_without_key_fails_cleanly(self) -> None:
        run_cli("compile", str(DEMO), "-o", str(self.tmp / "b"))
        with mock.patch.dict(os.environ, {"MEKO_API_KEY": ""}):
            with self.assertRaises(SystemExit) as ctx:
                run_cli("push", str(self.tmp / "b"), "--datapack-id", "dp-1", "--apply")
        self.assertIn("MEKO_API_KEY", str(ctx.exception))

    def test_decision_line(self) -> None:
        code, out, _ = run_cli(
            "decision", "DEC-0001", "Ledger entries are append-only", "--why", "audit",
            "--scope", "src/ledgerlite/**", "--check", "forbid `(?<!self)\\.status\\s*=(?!=)` in `src/**/*.py`",
            "--by", "claude-code",
        )
        self.assertEqual(code, 0)
        rec = parse_record(out.strip())
        assert rec is not None
        self.assertEqual((rec.id, rec.get("by")), ("DEC-0001", "claude-code"))
        code, _, err = run_cli("decision", "DEC-0002", "x", "--check", "forbid `(` in `src/**`")
        self.assertEqual(code, 2)
        self.assertIn("invalid regex", err)

    def test_report_without_runs_says_so(self) -> None:
        (self.tmp / "runs").mkdir()
        code, out, _ = run_cli("report", str(self.tmp / "runs"))
        self.assertEqual(code, 0)
        self.assertIn("No run records yet", out)


class RepoHygieneTest(unittest.TestCase):
    def iter_files(self):
        for dirpath, dirnames, filenames in os.walk(ROOT):
            dirnames[:] = [d for d in dirnames if d not in (".git", "__pycache__", "build")]
            for f in filenames:
                yield os.path.join(dirpath, f)

    def test_no_secrets_committed(self) -> None:
        for path in self.iter_files():
            try:
                with open(path, encoding="utf-8") as fh:
                    text = fh.read()
            except (UnicodeDecodeError, OSError):
                continue
            for pat in SECRET_PATTERNS:
                self.assertIsNone(pat.search(text), f"possible secret in {path}")

    def test_mcp_configs_parse_and_use_env_vars(self) -> None:
        for rel in ("demo-repo/.mcp.json", "config/claude-code/.mcp.json"):
            data = json.loads((ROOT / rel).read_text(encoding="utf-8"))
            meko = data["mcpServers"]["meko"]
            self.assertEqual(meko["type"], "http")  # a url without type is read as stdio and skipped
            self.assertEqual(meko["url"], "https://mcp.mekodata.ai/mcp")
            self.assertEqual(meko["headers"]["Authorization"], "Bearer ${MEKO_API_KEY}")
            self.assertTrue(meko["headers"]["User-Agent"])
        for rel in ("demo-repo/.codex/config.toml", "config/codex/config.toml"):
            meko = tomllib.loads((ROOT / rel).read_text(encoding="utf-8"))["mcp_servers"]["meko"]
            self.assertEqual(meko["url"], "https://mcp.mekodata.ai/mcp")
            self.assertEqual(meko["bearer_token_env_var"], "MEKO_API_KEY")

    def test_license_and_agent_files(self) -> None:
        self.assertIn("Copyright (c) 2026 Jayeskumar M", (ROOT / "LICENSE").read_text(encoding="utf-8"))
        claude = (DEMO / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertIn("@AGENTS.md", claude)  # one rules source, imported, not copied
        agents = (DEMO / "AGENTS.md").read_text(encoding="utf-8")
        for tool in ("context_search", "memory_add", "memory_search", "conversation_add_message"):
            self.assertIn(tool, agents)
        self.assertIn("REPLACE-WITH-DATAPACK-ID", (DEMO / "MEKO.md").read_text(encoding="utf-8"))

    def test_results_are_placeholders_until_real_runs_exist(self) -> None:
        results = (ROOT / "docs" / "RESULTS.md").read_text(encoding="utf-8")
        self.assertIn("PLACEHOLDER", results)
        runs = [p for p in (ROOT / "eval" / "runs").glob("*.json")]
        if not runs:
            self.assertNotRegex(results, r"\|\s*refunds\s*\|\s*(codex|claude-code)\s*\|")


if __name__ == "__main__":
    unittest.main()

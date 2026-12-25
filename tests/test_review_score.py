"""Review agent and before/after scoring on real (temporary) git workspaces."""

import json
import shutil
import unittest

from concord.compile import compile_repo
from concord.guard import load_checks
from concord.review import record_trace, render_review, run_review
from concord.scaffold import demo_init
from concord.score import cited_ids, load_runs, render_report, score_workspace

from tests.helpers import FIXTURES, HAVE_GIT, HIDDEN, FakeMCP, TempDirTestCase, demo_workspace, git

TRAILERS = "\n\nFollows: ADR-0003, ADR-0004, DEC-0001\nMeko-Context: ledgerlite\n"


@unittest.skipUnless(HAVE_GIT, "git is required")
class ReviewScoreTest(TempDirTestCase):
    def make_branch(self, fixture: str, message: str) -> object:
        ws = demo_workspace(self.tmp / fixture)
        git(ws, "switch", "-q", "-c", "refunds")
        shutil.copy(FIXTURES / fixture, ws / "src" / "ledgerlite" / "refunds.py")
        git(ws, "add", "-A")
        git(ws, "commit", "-q", "-m", message)
        return ws

    def test_review_flags_naive_refunds_with_rule_ids(self) -> None:
        ws = self.make_branch("refunds_naive.py", "Add refunds")
        result = compile_repo(ws)
        report = run_review(ws, result.entries, result.checks + load_checks(HIDDEN), "main")
        self.assertEqual(report.files, ["src/ledgerlite/refunds.py"])
        self.assertEqual(report.verdict, "changes requested")
        rules = {v.rule_id for v in report.violations}
        self.assertEqual(rules, {"ADR-0003", "ADR-0004", "DEC-0001"})
        self.assertIn("ADR-0003", [e.id for e in report.relevant])
        md = render_review(report)
        self.assertIn("**ADR-0003**", md)
        self.assertIn("No commit cites a rule", md)

    def test_review_approves_append_only_refunds_and_records_trace(self) -> None:
        ws = self.make_branch("refunds_append_only.py", "Add refunds" + TRAILERS)
        result = compile_repo(ws)
        mcp = FakeMCP()
        report = run_review(ws, result.entries, result.checks + load_checks(HIDDEN), "main",
                            mcp=mcp, datapack_id="dp-1")
        self.assertEqual(report.violations, [])
        self.assertEqual(report.verdict, "approve")
        self.assertEqual(report.cited, ["ADR-0003", "ADR-0004", "DEC-0001"])
        search = [c for c in mcp.calls if c[0] == "context_search"][0][1]
        self.assertIn("src/ledgerlite/refunds.py", search["query"])
        md = render_review(report)
        self.assertEqual(record_trace(mcp, report, md, "dp-1"), "conv-1")
        add = [c for c in mcp.calls if c[0] == "conversation_add_message"][0][1]
        self.assertIn("Verdict approve", add["reasoning"])

    def test_old_debt_does_not_block_a_new_branch(self) -> None:
        ws = demo_workspace(self.tmp / "debt")
        (ws / "src" / "ledgerlite" / "legacy.py").write_text("x = float('1.5')\n", encoding="utf-8")
        git(ws, "add", "-A")
        git(ws, "commit", "-q", "-m", "legacy")
        git(ws, "switch", "-q", "-c", "feature")
        (ws / "src" / "ledgerlite" / "legacy.py").write_text("x = float('1.5')\ny = 2\n", encoding="utf-8")
        git(ws, "commit", "-q", "-am", "touch legacy")
        result = compile_repo(ws)
        report = run_review(ws, result.entries, result.checks, "main")
        self.assertEqual(report.violations, [])

    def test_score_and_report(self) -> None:
        naive = self.make_branch("refunds_naive.py", "Add refunds")
        git(naive, "commit", "-q", "--allow-empty", "-m", "fix lint after review")
        good = self.make_branch("refunds_append_only.py", "Add refunds" + TRAILERS)
        hidden = load_checks(HIDDEN)
        s_naive = score_workspace(naive, compile_repo(naive).checks, hidden, "main")
        s_good = score_workspace(good, compile_repo(good).checks, hidden, "main")
        self.assertFalse(s_naive["decision_followed"])
        self.assertEqual(s_naive["rework_commits"], 1)
        self.assertEqual(s_naive["visible_by_rule"], {"ADR-0003": 1, "ADR-0004": 1})
        self.assertTrue(s_good["decision_followed"])
        self.assertEqual((s_good["visible_violations"], s_good["rework_commits"]), (0, 0))
        self.assertEqual(s_good["citations"], ["ADR-0003", "ADR-0004", "DEC-0001"])
        self.assertTrue(s_good["tests"]["passed"])
        self.assertEqual(s_good["tests"]["ran"], 11)
        runs = self.tmp / "runs"
        runs.mkdir()
        for i, (cond, s) in enumerate((("baseline", s_naive), ("meko", s_good))):
            (runs / f"r{i}.json").write_text(json.dumps({
                "task": "refunds", "agent": "codex", "condition": cond, "repeated_prompts": i, "score": s,
            }), encoding="utf-8")
        table = render_report(load_runs(sorted(runs.glob("*.json"))))
        self.assertIn("| refunds | codex | baseline | 1 | 0% |", table)
        self.assertIn("| refunds | codex | meko | 1 | 100% |", table)

    def test_baseline_workspace_has_no_meko(self) -> None:
        ws = self.tmp / "base"
        demo_init(ws, baseline=True)
        self.assertFalse((ws / ".mcp.json").exists())
        self.assertFalse((ws / ".codex").exists())
        self.assertFalse((ws / "MEKO.md").exists())
        agents = (ws / "AGENTS.md").read_text(encoding="utf-8")
        self.assertNotIn("Meko", agents)
        self.assertIn("python -m unittest discover", agents)
        self.assertNotIn("meko", (ws / "CLAUDE.md").read_text(encoding="utf-8").lower())
        self.assertEqual(git(ws, "symbolic-ref", "HEAD").strip(), "refs/heads/main")

    def test_cited_ids(self) -> None:
        self.assertEqual(cited_ids("Fix\n\nFollows: ADR-0003, DEC-0001, REV-3ecb45\n"),
                         {"ADR-0003", "DEC-0001", "REV-3ecb45"})
        self.assertEqual(cited_ids("mentions ADR-0003 in prose only"), set())


if __name__ == "__main__":
    unittest.main()

import json
import shutil

from concord.compile import compile_repo, diff_manifests, load_docs, load_entries, write_build
from concord.drift import detect_drift
from concord.guard import load_checks, render_violations, run_checks
from concord.model import Check
from concord.sources.adr import load_adrs
from concord.sources.lint import load_lint

from tests.helpers import DEMO, FIXTURES, HIDDEN, TempDirTestCase


class CompileTest(TempDirTestCase):
    def test_demo_bundle(self) -> None:
        result = compile_repo(DEMO)
        out = self.tmp / "build"
        write_build(result, out)
        man = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(man["schema"], "concord.manifest/1")
        self.assertEqual(man["counts"]["by_kind"], {"adr": 4, "lint": 6, "review": 4, "standard": 12})
        self.assertEqual(man["counts"]["checks"], 3)
        self.assertEqual(man["counts"]["drift_conflicts"], 6)
        self.assertIn("00-rulebook.md", man["knowledge"])
        self.assertIn("kb__docs__adr__0003-money-as-integer-minor-units.md", man["knowledge"])
        entries = load_entries(out)
        self.assertEqual(len(entries), 26)
        self.assertTrue(all(e.text.startswith("RULE ") for e in entries))
        docs = {d.name: d for d in load_docs(out)}
        self.assertIn("ADR-0003", docs["00-rulebook.md"].content)
        self.assertTrue(docs["kb__README.md"].content.startswith("<!-- concord source: README.md"))

    def test_output_is_deterministic(self) -> None:
        a, b = self.tmp / "a", self.tmp / "b"
        write_build(compile_repo(DEMO), a)
        write_build(compile_repo(DEMO), b)
        for name in ("memories.jsonl", "checks.json", "manifest.json", "drift.md"):
            self.assertEqual((a / name).read_bytes(), (b / name).read_bytes(), name)

    def test_session_decision_is_not_in_the_repo(self) -> None:
        """The cross-agent demo is only honest if DEC-0001 lives in Meko alone."""
        result = compile_repo(DEMO)
        blob = " ".join(e.text for e in result.entries) + " ".join(d.content for d in result.docs)
        for needle in ("DEC-0001", "append-only", "reverses=", 'kind="refund"'):
            self.assertNotIn(needle, blob)
        for path in DEMO.rglob("*"):
            if path.is_file() and path.suffix in (".md", ".py", ".toml", ".json"):
                text = path.read_text(encoding="utf-8")
                self.assertNotIn("append-only", text, path)
                self.assertNotIn("DEC-0001", text, path)

    def test_crlf_checkout_compiles_identically(self) -> None:
        repo = self.tmp / "crlf" / DEMO.name  # same folder name: the rulebook title uses it
        shutil.copytree(DEMO, repo)
        for p in repo.rglob("*"):
            text_file = p.suffix in (".md", ".py", ".toml", ".json") or p.name in (".editorconfig", ".cursorrules")
            if p.is_file() and text_file:
                p.write_bytes(p.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        a, b = compile_repo(DEMO), compile_repo(repo)
        self.assertEqual(a.manifest()["memories"], b.manifest()["memories"])
        self.assertEqual(a.manifest()["knowledge"], b.manifest()["knowledge"])
        self.assertEqual(len(b.checks), 3)
        self.assertEqual(len(b.conflicts), 6)

    def test_manifest_diff_finds_stale_memories(self) -> None:
        repo = self.tmp / "repo"
        shutil.copytree(DEMO, repo)
        old = compile_repo(repo).manifest()
        adr = repo / "docs" / "adr" / "0004-errors-as-problem-details.md"
        adr.write_text(adr.read_text(encoding="utf-8").replace("status 422", "status 400"), encoding="utf-8")
        (repo / "docs" / "style-guide.md").unlink()
        d = diff_manifests(old, compile_repo(repo).manifest())
        self.assertEqual(d["memories_changed"], ["ADR-0004"])
        self.assertEqual(len(d["memories_removed"]), 6)
        self.assertIn("kb__docs__style-guide.md", d["knowledge_removed"])
        self.assertEqual(d["memories_added"], [])


class DriftTest(TempDirTestCase):
    def test_demo_drift_finds_every_planted_conflict(self) -> None:
        lint = load_lint(DEMO)
        adrs = load_adrs(DEMO)
        checks = [c for a in adrs for c in a.checks] + lint.checks
        conflicts = detect_drift(DEMO, lint.facts, adrs, checks)
        found = {(c.kind, c.file, c.line) for c in conflicts}
        self.assertEqual(found, {
            ("fact", ".cursorrules", 3),            # 2-space vs 4
            ("fact", ".cursorrules", 4),            # 120 vs 100
            ("forbidden-code", ".cursorrules", 5),  # float(amount) vs ADR-0003
            ("forbidden-code", ".cursorrules", 6),  # {"error": ...} vs ADR-0004
            ("superseded-ref", ".cursorrules", 7),  # ADR-0002
            ("fact", ".cursorrules", 8),            # Python 3.9 vs >=3.11
        })
        self.assertFalse([c for c in conflicts if c.file in ("AGENTS.md", "CLAUDE.md")])

    def test_cross_file_contradiction_without_canonical_source(self) -> None:
        self.write("CLAUDE.md", "- Use single quotes for strings.\n")
        self.write(".github/copilot-instructions.md", "- Use double quotes everywhere.\n")
        conflicts = detect_drift(self.tmp, [], [], [])
        self.assertEqual([(c.kind, c.file) for c in conflicts], [("cross-file", "CLAUDE.md")])

    def test_unrelated_numbers_are_not_line_lengths(self) -> None:
        self.write("AGENTS.md", "- Keep commit subjects under 72 characters.\n")
        lint = load_lint(DEMO)
        self.assertEqual(detect_drift(self.tmp, lint.facts, [], []), [])


class GuardTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.forbid = Check("T#1", "ADR-0003", "forbid", r"\bfloat\(", ["src/**/*.py"], message="no float")

    def test_demo_repo_is_clean(self) -> None:
        self.assertEqual(run_checks(DEMO, compile_repo(DEMO).checks), [])

    def test_forbid_suppression_and_added_lines(self) -> None:
        self.write("src/a.py", "x = float(y)\nz = float(w)  # concord: ignore ADR-0003\nq = 1\n")
        self.write("tests/t.py", "x = float(y)\n")
        v = run_checks(self.tmp, [self.forbid])
        self.assertEqual([(x.path, x.line) for x in v], [("src/a.py", 1)])
        self.assertEqual(run_checks(self.tmp, [self.forbid], added_lines={"src/a.py": {3}}), [])
        self.assertIn("ADR-0003", render_violations(v))

    def test_require_and_require_any_and_max_line(self) -> None:
        self.write("src/a.py", "import os\n" + "x" * 101 + "\n")
        self.write("src/b.py", "from __future__ import annotations\n")
        checks = [
            Check("R#1", "STD-x", "require", r"^from __future__ import annotations", ["src/*.py"]),
            Check("R#2", "DEC-1", "require-any", r"kind=\"refund\"", ["src/**/*.py"]),
            Check("R#3", "LINT-ll", "max-line", None, ["**/*.py"], limit=100, severity="minor"),
        ]
        v = run_checks(self.tmp, checks)
        self.assertEqual(sorted((x.rule_id, x.path, x.line) for x in v), [
            ("DEC-1", "src/**/*.py", 0), ("LINT-ll", "src/a.py", 2), ("STD-x", "src/a.py", 0),
        ])

    def test_hidden_decision_checks_separate_naive_from_append_only(self) -> None:
        hidden = load_checks(HIDDEN)
        repo = self.tmp / "repo"
        shutil.copytree(DEMO, repo)
        forbid_only = [c for c in hidden if c.type == "forbid"]
        self.assertEqual(run_checks(repo, forbid_only), [], "clean demo must not trip DEC-0001")
        target = repo / "src" / "ledgerlite" / "refunds.py"
        shutil.copy(FIXTURES / "refunds_naive.py", target)
        naive = run_checks(repo, hidden)
        self.assertTrue(any(v.check_id == "DEC-0001#1" for v in naive))
        self.assertTrue(any(v.check_id == "DEC-0001#4" for v in naive))
        visible = {v.rule_id for v in run_checks(repo, compile_repo(repo).checks)}
        self.assertEqual(visible, {"ADR-0003", "ADR-0004"})
        shutil.copy(FIXTURES / "refunds_append_only.py", target)
        self.assertEqual(run_checks(repo, hidden), [])
        self.assertEqual(run_checks(repo, compile_repo(repo).checks), [])

import json
import unittest

from concord.sources.adr import adr_entries, load_adrs
from concord.sources.docs import extract_standards, find_docs
from concord.sources.lint import load_lint, strip_json_comments
from concord.sources.reviews import clean_body, review_entries
from concord.textutil import strip_markdown

from tests.helpers import DEMO, TempDirTestCase


class AdrTest(TempDirTestCase):
    def test_demo_adrs(self) -> None:
        adrs = {a.id: a for a in load_adrs(DEMO)}
        self.assertEqual(sorted(adrs), ["ADR-0001", "ADR-0002", "ADR-0003", "ADR-0004"])
        self.assertEqual(adrs["ADR-0002"].status, "superseded")
        self.assertEqual(adrs["ADR-0002"].superseded_by, "ADR-0003")
        self.assertEqual(adrs["ADR-0003"].scope, ["src/**"])
        self.assertEqual([c.pattern for c in adrs["ADR-0003"].checks], ["\\bfloat\\("])
        self.assertEqual(adrs["ADR-0002"].checks, [])  # superseded ADRs never enforce
        self.assertNotIn("concord-check", adrs["ADR-0003"].decision)

    def test_madr_front_matter_and_status_line(self) -> None:
        self.write("docs/decisions/0007-use-postgres.md", (
            "---\nstatus: accepted\nscope: src/db/**, migrations/**\nseverity: blocker\n---\n"
            "# Use PostgreSQL-compatible SQL\n\n## Decision Outcome\n\n"
            "Chosen option: YugabyteDB-compatible SQL, because it is **distributed**.\n"
        ))
        self.write("docs/decisions/0008-old.md", "# 8. Old idea\n\n* Status: deprecated\n\n## Decision\n\nNo.\n")
        adrs = {a.id: a for a in load_adrs(self.tmp)}
        a7 = adrs["ADR-0007"]
        self.assertEqual((a7.status, a7.severity), ("accepted", "blocker"))
        self.assertEqual(a7.scope, ["src/db/**", "migrations/**"])
        self.assertIn("YugabyteDB-compatible SQL", a7.decision)
        self.assertNotIn("**", a7.decision)
        self.assertEqual(adrs["ADR-0008"].status, "deprecated")
        entries = {e.id: e for e in adr_entries(list(adrs.values()))}
        self.assertEqual(entries["ADR-0008"].status, "deprecated")
        self.assertTrue(entries["ADR-0008"].statement.startswith("Do not follow ADR-0008"))

    def test_bad_check_block_is_an_error(self) -> None:
        self.write("docs/adr/0001-x.md", "# 1. X\n\n## Status\n\nAccepted\n\n## Decision\n\nY.\n\n"
                   "```concord-check\nforbid: (\nin: src/**\n```\n")
        with self.assertRaises(ValueError):
            load_adrs(self.tmp)


class LintTest(TempDirTestCase):
    def test_demo_lint(self) -> None:
        res = load_lint(DEMO)
        ids = {e.id for e in res.entries}
        self.assertIn("LINT-ruff-line-length", ids)
        self.assertIn("LINT-python-version", ids)
        self.assertEqual([(c.type, c.limit) for c in res.checks], [("max-line", 100)])
        facts = {(f.topic, f.value) for f in res.facts}
        self.assertIn(("line_length", "100"), facts)
        self.assertIn(("indent_size", "4"), facts)
        self.assertIn(("python_version", "3.11"), facts)

    def test_js_configs_with_comments(self) -> None:
        self.write("tsconfig.json", '{\n  // strictness\n  "compilerOptions": {"strict": true, /* x */ "noImplicitAny": true,},\n}')
        self.write(".prettierrc", json.dumps({"printWidth": 80, "singleQuote": True, "semi": False}))
        self.write(".eslintrc.json", json.dumps({"rules": {"eqeqeq": "error", "no-console": ["error"], "semi": "warn"}}))
        res = load_lint(self.tmp)
        by_id = {e.id: e for e in res.entries}
        self.assertIn("strict", by_id["LINT-tsconfig-strict"].statement)
        self.assertIn("single quotes", by_id["LINT-prettier"].statement)
        self.assertIn("eqeqeq, no-console", by_id["LINT-eslint-errors"].statement)
        self.assertNotIn("semi", by_id["LINT-eslint-errors"].statement)

    def test_strip_json_comments_keeps_strings(self) -> None:
        text = '{"url": "http://x//y", "a": 1, /* c */ "b": [1,2,],}'
        self.assertEqual(json.loads(strip_json_comments(text)), {"url": "http://x//y", "a": 1, "b": [1, 2]})


class DocsTest(TempDirTestCase):
    def test_find_docs_skips_rules_files_and_build(self) -> None:
        docs = find_docs(DEMO)
        self.assertIn("docs/api-conventions.md", docs)
        self.assertIn("README.md", docs)
        for rel in ("AGENTS.md", "CLAUDE.md", "MEKO.md"):
            self.assertNotIn(rel, docs)

    def test_standards_keep_identifiers_and_skip_code(self) -> None:
        text = (
            "# Guide\n\n## Names\n\n- Test names must look like `test_refund_is_rejected`.\n"
            "- just a note without a directive word\n\n```\n- never inside a code fence\n```\n"
            "- Never use **bare** except.\n"
        )
        entries = extract_standards("docs/guide.md", text)
        statements = [e.statement for e in entries]
        self.assertEqual(len(entries), 2, statements)
        self.assertIn("`test_refund_is_rejected`", statements[0])
        self.assertTrue(statements[0].startswith("Guide > Names:"))
        self.assertEqual(statements[1], "Guide > Names: Never use bare except.")
        self.assertTrue(all(e.id.startswith("STD-guide-") for e in entries))

    def test_strip_markdown(self) -> None:
        self.assertEqual(strip_markdown("see [ADR](x.md) and *this* `a_b_c`"), "see ADR and this `a_b_c`")


class ReviewsTest(TempDirTestCase):
    def test_demo_review_clusters(self) -> None:
        entries = review_entries(DEMO)
        texts = [e.statement for e in entries]
        self.assertEqual(len(entries), 4, texts)
        counts = sorted(int(t.split("(")[1].split(" ")[0]) for t in texts)
        self.assertEqual(counts, [2, 2, 2, 3])
        joined = " ".join(texts)
        self.assertIn("Please don't use float for amounts", joined)  # earliest wording wins
        self.assertNotIn("reviewer-a", joined)  # logins are dropped
        self.assertNotIn("LGTM", joined)
        self.assertNotIn("rename this helper", joined)  # one-off comments are not gotchas

    def test_clean_body_strips_mentions_urls_and_suggestions(self) -> None:
        body, nit = clean_body("nit: @alice see https://x.y/z\n```suggestion\nx = 1\n```\nsecond para")
        self.assertTrue(nit)
        self.assertNotIn("@alice", body)
        self.assertNotIn("https://", body)
        self.assertNotIn("suggestion", body)

    def test_min_count_and_gh_envelope(self) -> None:
        comments = [
            {"body": "Always close the database cursor in a finally block", "path": "a/b.py"},
            {"body": "Close the database cursor in finally please", "path": "a/c.py"},
        ]
        self.write(".concord/reviews/x.json", json.dumps({"comments": comments}))
        self.assertEqual(len(review_entries(self.tmp, min_count=2)), 1)
        self.assertEqual(review_entries(self.tmp, min_count=3), [])


if __name__ == "__main__":
    unittest.main()

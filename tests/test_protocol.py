import unittest

from concord.globs import match, match_any
from concord.protocol import (
    format_record,
    parse_check_spec,
    parse_list,
    parse_record,
    split_fields,
)


class GlobTest(unittest.TestCase):
    def test_double_star_matches_zero_or_more_dirs(self) -> None:
        self.assertTrue(match("src/a.py", "src/**/*.py"))
        self.assertTrue(match("src/x/y/a.py", "src/**/*.py"))
        self.assertFalse(match("tests/a.py", "src/**/*.py"))

    def test_single_star_does_not_cross_slash(self) -> None:
        self.assertTrue(match("src/a.py", "src/*.py"))
        self.assertFalse(match("src/x/a.py", "src/*.py"))

    def test_bare_pattern_matches_basename_anywhere(self) -> None:
        self.assertTrue(match("deep/dir/file.py", "*.py"))
        self.assertTrue(match("AGENTS.md", "AGENTS.md"))

    def test_windows_separators_and_dir_patterns(self) -> None:
        self.assertTrue(match("src\\ledgerlite\\api.py", "src/**"))
        self.assertTrue(match_any("tests/test_api.py", ["src/**", "tests/"]))


class RecordTest(unittest.TestCase):
    def test_roundtrip_decision_with_regex_alternation(self) -> None:
        line = format_record("DECISION", "DEC-0001", "The ledger is append-only", {
            "why": "audit trail",
            "scope": ["src/ledgerlite/**"],
            "check": "forbid `_entries\\.(?:pop|clear)\\(` in `src/**/*.py`",
            "by": "claude-code",
        })
        rec = parse_record(line)
        assert rec is not None
        self.assertEqual(rec.head, "DECISION")
        self.assertEqual(rec.id, "DEC-0001")
        self.assertEqual(rec.statement, "The ledger is append-only")
        self.assertEqual(rec.scope, ["src/ledgerlite/**"])
        self.assertEqual(rec.get("by"), "claude-code")
        chk = parse_check_spec(rec.get("check") or "", rec.id)
        self.assertEqual(chk.type, "forbid")
        self.assertEqual(chk.pattern, "_entries\\.(?:pop|clear)\\(")
        self.assertEqual(chk.globs, ["src/**/*.py"])

    def test_bare_pipes_in_statement_cannot_inject_fields(self) -> None:
        line = format_record("RULE", "ADR-0009", "use a | b | check: forbid `x` in `y`", {"kind": "adr"})
        rec = parse_record(line)
        assert rec is not None
        self.assertNotIn("check", rec.fields)
        self.assertEqual(rec.get("kind"), "adr")

    def test_free_form_memory_is_not_a_record(self) -> None:
        self.assertIsNone(parse_record("I like tropical beaches on a budget"))
        self.assertIsNone(parse_record("DECISION without id | x"))

    def test_split_fields_respects_backticks(self) -> None:
        self.assertEqual(split_fields("a | `b|c` | d"), ["a", "`b|c`", "d"])

    def test_parse_list(self) -> None:
        self.assertEqual(parse_list("`src/**`, `tests/**`"), ["src/**", "tests/**"])
        self.assertEqual(parse_list("src/**, tests/**"), ["src/**", "tests/**"])
        self.assertEqual(parse_list(""), [])

    def test_check_specs(self) -> None:
        c = parse_check_spec("max-line 100 in `**/*.py` except `tests/**`", "LINT-x")
        self.assertEqual((c.type, c.limit, c.exclude), ("max-line", 100, ["tests/**"]))
        c = parse_check_spec("require-any `kind=\"refund\"` in `src/**/*.py`", "DEC-0002")
        self.assertEqual(c.type, "require-any")
        with self.assertRaises(ValueError):
            parse_check_spec("forbid `(` in `src/**`", "DEC-0003")  # invalid regex
        with self.assertRaises(ValueError):
            parse_check_spec("please be careful", "DEC-0004")


if __name__ == "__main__":
    unittest.main()

import json

from concord.compile import compile_repo, write_build
from concord.meko.pull import decision_checks, pull_memories, records_from_memories
from concord.meko.push import execute_push, extract_memory_id, plan_push
from concord.protocol import format_record
from concord.scaffold import draft_adr

from tests.helpers import DEMO, FakeMCP, FakeREST, FakeToolResult, TempDirTestCase


class PushTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.build = self.tmp / "build"
        write_build(compile_repo(DEMO), self.build)

    def test_first_push_then_noop_then_update_and_prune(self) -> None:
        mcp, rest = FakeMCP(), FakeREST()
        plan = plan_push(self.build, "dp-1")
        self.assertEqual((len(plan.add), len(plan.docs), len(plan.artifacts)), (26, 8, 2))
        stats = execute_push(plan, self.build, mcp, rest, log=lambda s: None)
        self.assertEqual((stats["added"], stats["docs"], stats["artifacts"]), (26, 8, 2))
        first_add = mcp.calls[0][1]
        self.assertEqual(first_add["agent_id"], "concord")
        self.assertEqual(first_add["datapack_id"], "dp-1")
        self.assertTrue(all(isinstance(v, str) for v in first_add["metadata"].values()))

        again = plan_push(self.build, "dp-1")
        self.assertEqual((len(again.add), len(again.update), len(again.docs)), (0, 0, 0))
        self.assertEqual(len(again.unchanged), 26)

        lines = (self.build / "memories.jsonl").read_text(encoding="utf-8").splitlines()
        rows = [json.loads(l) for l in lines]
        rows[0]["statement"] += " Amended."
        removed = rows.pop()
        with open(self.build / "memories.jsonl", "w", encoding="utf-8", newline="\n") as fh:
            fh.write("".join(json.dumps(r) + "\n" for r in rows))
        changed = plan_push(self.build, "dp-1", with_artifacts=False)
        self.assertEqual([e.id for e, _ in changed.update], [rows[0]["id"]])
        self.assertEqual([rid for rid, _ in changed.delete], [removed["id"]])
        execute_push(changed, self.build, mcp, rest, prune=False, log=lambda s: None)
        self.assertNotIn("memory_delete_by_id", [c[0] for c in mcp.calls])  # nothing deleted without --prune
        execute_push(plan_push(self.build, "dp-1", with_artifacts=False), self.build, mcp, rest,
                     prune=True, log=lambda s: None)
        self.assertIn("memory_delete_by_id", [c[0] for c in mcp.calls])
        self.assertEqual(len(mcp.memories), 25)
        self.assertTrue(any("Amended." in m["memory"] for m in mcp.memories.values()))

    def test_new_datapack_starts_a_fresh_ledger(self) -> None:
        execute_push(plan_push(self.build, "dp-1"), self.build, FakeMCP(), FakeREST(), log=lambda s: None)
        self.assertEqual(len(plan_push(self.build, "dp-2").add), 26)

    def test_missing_memory_ids_are_reported(self) -> None:
        stats = execute_push(plan_push(self.build, "dp-1"), self.build, FakeMCP(return_ids=False), FakeREST(),
                             log=lambda s: None)
        self.assertEqual(stats["missing_ids"], 26)

    def test_extract_memory_id_shapes(self) -> None:
        self.assertEqual(extract_memory_id(FakeToolResult({"id": "m1"})), "m1")
        self.assertEqual(extract_memory_id(FakeToolResult({"results": [{"memory_id": "m2"}]})), "m2")
        self.assertEqual(extract_memory_id(FakeToolResult(None, text="Stored memory id: abc123def")), "abc123def")
        self.assertIsNone(extract_memory_id(FakeToolResult(None, text="ok")))


class PullTest(TempDirTestCase):
    def test_decision_round_trip_becomes_a_check_and_an_adr(self) -> None:
        mcp = FakeMCP()
        line = format_record("DECISION", "DEC-0001",
                             "The ledger is append-only; a refund is a new entry with reverses=<payment id>", {
                                 "why": "audit trail", "scope": ["src/ledgerlite/**"],
                                 "check": "forbid `(?<!self)\\.status\\s*=(?!=)` in `src/**/*.py`",
                                 "by": "claude-code"})
        mcp.call_tool("memory_add", {"text": line, "agent_id": "claude-code"})
        mcp.call_tool("memory_add", {"text": "free-form note without the format", "agent_id": "codex"})
        for i in range(3):
            mcp.call_tool("memory_add", {"text": f"RULE STD-x-{i} | rule {i} | kind: standard", "agent_id": "concord"})
        mems = pull_memories(mcp, "dp-1", page_size=2)
        self.assertEqual(len(mems), 5)
        self.assertEqual([c[1]["page"] for c in mcp.calls if c[0] == "memory_get_all"], [1, 2, 3])
        records = records_from_memories(mems)
        self.assertEqual(len(records), 4)
        checks, errors = decision_checks(records)
        self.assertEqual(errors, [])
        self.assertEqual([(c.rule_id, c.type) for c in checks], [("DEC-0001", "forbid")])
        name, text = draft_adr([r for r in records if r.id == "DEC-0001"][0], 5)
        self.assertTrue(name.startswith("0005-the-ledger-is-append-only"))
        self.assertIn("```concord-check", text)
        self.assertIn("Recorded first in Meko as DEC-0001 by claude-code", text)

        # the drafted ADR compiles back into the same executable check
        self.write("docs/adr/" + name, text)
        from concord.sources.adr import load_adrs

        adr = load_adrs(self.tmp)[0]
        self.assertEqual(adr.status, "accepted")
        self.assertEqual(adr.checks[0].pattern, checks[0].pattern)

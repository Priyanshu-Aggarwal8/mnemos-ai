"""Unit tests for the Mnemos AI Agent Harness (hash chain, hooks, skills, loop guards)."""
import sys
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from harness import (
    AuditChainRecorder,
    HookContext,
    LoopGuard,
    LoopGuardTripped,
    format_skills_block,
    match_skills,
    run_hook_pipeline,
    verify_chain,
)


class AuditChainTests(unittest.TestCase):
    def test_valid_chain_and_tamper_detection(self) -> None:
        rec = AuditChainRecorder(run_id="run-1", org_id="org-1")
        rec.record(span_type="hook", name="before_agent", input_data={"prompt": "hi"}, output_data={"ok": True})
        rec.record(span_type="llm_call", name="embedroute", input_data={"messages": 2}, output_data={"text": "hello"})
        rec.record(span_type="loop_decision", name="react", input_data={"step": 1}, output_data={"stop": True})

        spans = [s.to_dict() for s in rec.spans]
        check = verify_chain(spans)
        self.assertTrue(check["valid"])
        self.assertEqual(check["verified_spans"], 3)

        # Tamper with span 1 output -> chain MUST fail
        spans[1]["output_json"] = '{"text":"TAMPERED"}'
        bad = verify_chain(spans)
        self.assertFalse(bad["valid"])
        self.assertEqual(bad["broken_at_seq"], 1)


class HooksTests(unittest.TestCase):
    def test_redact_and_block_hooks(self) -> None:
        hooks = [
            {"name": "pii", "event": "before_model", "hook_type": "redact_pii", "priority": 1, "enabled": True},
            {"name": "guard", "event": "before_model", "hook_type": "block_keywords", "config_json": '{"keywords":["drop table"]}', "priority": 2, "enabled": True},
        ]
        ctx = HookContext(event="before_model", text="email me at alice@example.com with sk-1234567890abcdef")
        out = run_hook_pipeline(ctx, hooks)
        self.assertFalse(out.blocked)
        self.assertIn("[REDACTED_EMAIL]", out.text)
        self.assertIn("[REDACTED_SECRET]", out.text)

        blocked_ctx = HookContext(event="before_model", text="please DROP TABLE users")
        blocked = run_hook_pipeline(blocked_ctx, hooks)
        self.assertTrue(blocked.blocked)


class SkillsTests(unittest.TestCase):
    def test_progressive_skill_matching(self) -> None:
        skills = [
            {"name": "SQL Expert", "trigger_keywords": "sql, postgres, query", "instructions_md": "Always use parameterized SQL.", "enabled": True},
            {"name": "Finance", "trigger_keywords": "emi, loan, interest", "instructions_md": "Show amortization formula.", "enabled": True},
        ]
        matched = match_skills("Calculate loan EMI for 10L", skills)
        self.assertEqual([s["name"] for s in matched], ["Finance"])
        self.assertIn("amortization", format_skills_block(matched))


class LoopGuardTests(unittest.TestCase):
    def test_doom_loop_and_max_iterations(self) -> None:
        guard = LoopGuard(loop_mode="react", max_iterations=2, max_tool_calls=5, doom_loop_threshold=2)
        guard.check_step()
        guard.check_tool_call("emi_calculator", {"p": 100})
        with self.assertRaises(LoopGuardTripped) as cm:
            guard.check_tool_call("emi_calculator", {"p": 100})
        self.assertEqual(cm.exception.code, "doom_loop")

        guard2 = LoopGuard(max_iterations=1)
        guard2.check_step()
        with self.assertRaises(LoopGuardTripped) as cm2:
            guard2.check_step()
        self.assertEqual(cm2.exception.code, "max_iterations")


if __name__ == "__main__":
    unittest.main()

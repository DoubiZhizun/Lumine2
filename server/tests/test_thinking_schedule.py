"""CPU-only scheduling regressions; no model loading or GPU dependencies."""
from types import SimpleNamespace
from unittest.mock import Mock
import unittest

from tests.server_harness import load_server


class ThinkingScheduleTests(unittest.TestCase):
    def setUp(self):
        self.state = SimpleNamespace(steps_since_thinking=0, history=[])
        self.ns = load_server()
        self.ns.update(_state=self.state, _force_thinking_steps=135,
                       _reasoning=True)

    def turn(self, voluntary=False):
        forced = self.ns["_should_force_thinking"]()
        self.ns["_record_thinking_result"](forced or voluntary)
        return forced

    def test_forces_135th_turn_and_repeats(self):
        self.assertEqual([i for i in range(1, 271) if self.turn()], [135, 270])

    def test_voluntary_thought_restarts_interval(self):
        for _ in range(100):
            self.assertFalse(self.turn())
        self.assertFalse(self.turn(voluntary=True))
        self.assertEqual([i for i in range(1, 136) if self.turn()], [135])

    def test_one_forces_every_turn(self):
        self.ns["_force_thinking_steps"] = 1
        self.assertTrue(all(self.turn() for _ in range(5)))

    def test_session_reset_restarts_interval(self):
        self.state = self.ns["SessionState"]()
        self.ns["_state"] = self.state
        for _ in range(134):
            self.assertFalse(self.turn())
        self.state.reset()
        self.assertEqual([i for i in range(1, 136) if self.turn()], [135])

    def test_nonpositive_disables_forcing(self):
        for limit in (0, -1, -10):
            with self.subTest(limit=limit):
                self.ns["_force_thinking_steps"] = limit
                self.state.steps_since_thinking = 1000
                self.assertFalse(self.turn())

    def test_history_trim_preserves_schedule(self):
        self.ns.update(_reasoning=False, _action_window_frames=135)
        for _ in range(134):
            self.assertFalse(self.turn())
            self.state.history.extend([{}, {}])
            self.ns["_advance_context_window"]()
        self.assertEqual(len(self.state.history), 268)
        self.assertTrue(self.turn())
        self.state.history.extend([{}, {}])
        self.ns["_advance_context_window"]()
        self.assertEqual(len(self.state.history), 268)
        self.assertEqual([i for i in range(1, 136) if self.turn()], [135])

    def test_external_prefill_keeps_native_thought_due_and_history_boundary(self):
        state = SimpleNamespace(req=SimpleNamespace(pos=10, rope_pos=10),
            system_prefix=0, turn_kv_counts=[10], turn_rope_counts=[10], turn_mtp_counts=[1],
            total_turns=1, episode_turns=1, steps_since_thinking=134, last_request_ts=0.0)
        external = {'id':'hint','text':'先核对任务'}
        seen = []
        def decode(*args, **kwargs):
            seen.append(kwargs.get('force_thinking'))
            state.req.pos += 5; state.req.rope_pos += 5
            return 'action',5,dict(started_thinking=True,external_thought=external,
                                    carried_prev=0,net_mtp=1)
        self.ns.update(_state=state,_reasoning=True,
            _prepare_chat=lambda m:(m,[],None,0,False),_prefill_and_decode=decode,
            _account_pending_close=lambda kv,rope,c:(kv,rope))
        _,extras=self.ns['_run_turn']([{'role':'user','content':'frame'}],32,.5)
        self.assertTrue(seen[0]);self.assertFalse(extras['self_thinking'])
        self.assertTrue(extras['started_thinking'])
        self.assertEqual(state.steps_since_thinking,135)
        self.assertTrue(self.ns['_should_force_thinking']())
        external=None
        _,extras=self.ns['_run_turn']([{'role':'user','content':'next frame'}],32,.5)
        self.assertTrue(extras['self_thinking'])
        self.assertEqual(state.steps_since_thinking,0)


if __name__ == "__main__":
    unittest.main()

"""Outcome attribution, real input acknowledgements and coupled failure guards."""
from dataclasses import replace
import json
from lumine2_client.planner.config import PlannerConfig
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from lumine2_client.planner.learning import new_receipt, applied_slice
from lumine2_client.planner.protocol import validate_decision
from lumine2_client.planner.provider import ProviderFailure
import test_planner as fixtures
from test_planner import decision, wire


class InputReceiptTests(unittest.TestCase):
    def test_failed_backend_command_has_no_acknowledged_slice(self):
        from lumine2_client.env.game_env import GeneralGameEnv
        env=GeneralGameEnv.__new__(GeneralGameEnv)
        env._check_realtime_input=lambda:None
        env._focus_wait_seconds=0;env.active_keys=set();env._executing_realtime=True
        env.action_duration=0;env._wait=lambda _:None
        env.inputs=SimpleNamespace(set_key=lambda *_:False)
        env.batch_receipt=new_receipt()
        with self.assertRaises(RuntimeError):env._execute_one_step_unlogged(((0,0,0),['w']))
        self.assertEqual(env.batch_receipt['applied_slices'],0)
        env.active_keys.clear();env.inputs.set_key=lambda *_:True
        env._execute_one_step_unlogged(((0,0,0),['w']))
        self.assertEqual(env.batch_receipt['key_slices'],{'w':1})


class CouplingTests(unittest.TestCase):
    setUp = fixtures.PlannerTests.setUp
    tearDown = fixtures.PlannerTests.tearDown
    make_harness = fixtures.PlannerTests.make_harness
    observe = fixtures.PlannerTests.observe

    def test_next_visual_round_does_not_require_an_action_receipt_or_wait(self):
        calls=[]
        h=self.make_harness(lambda _:(calls.append(1) or wire(decision())))
        h._round();h._round()
        self.assertEqual(len(calls),2)

    def test_new_instruction_is_not_held_by_a_verification_window(self):
        h=self.make_harness();h._round();old=h.snapshot(0)
        h.provider=fixtures.FakeProvider(lambda _:wire(decision(text='换一个方向')))
        h._round()
        self.assertNotEqual(h.snapshot(1)['plan_version'],old['plan_version'])
        self.assertEqual(h.snapshot(1)['text'],'换一个方向')
        self.assertTrue(h.current(old))

    def test_legacy_automatic_assessments_are_preserved_but_not_sent_to_model(self):
        h=self.make_harness();legacy={'attempts':[{'outcome':'not_followed','key_slices':{'w':6}}]}
        h.store.save_state('learning_v1',legacy)
        seen=[];h.provider=fixtures.FakeProvider(lambda request:(seen.append(request) or wire(decision())))
        h._round()
        text=json.dumps(seen,ensure_ascii=False)
        self.assertNotIn('not_followed',text);self.assertNotIn('key_slices',text)
        self.assertEqual(h.store.state('learning_v1'),legacy)

    def test_adaptive_actor_accepts_a_thought_with_actions(self):
        from lumine2_client.model.inference import infer_action
        from lumine2_client.planner.learning import GOAL_MARKER
        h=self.make_harness(actor_mode='adaptive');h._round()
        model=SimpleNamespace(complete=lambda *a,**k:'synthetic',last_request_timing=None,last_reasoning_context=None)
        _,action,row=infer_action(model,object(),'goal',{'role':'system','content':GOAL_MARKER},0,
                                 lambda _:None,lambda _:('synthetic test reasoning',[((0,0,0),['f'])]),planner=h)
        self.assertTrue(action);self.assertNotIn('error',row);self.assertTrue(row['reasoning_emitted'])

    def test_context_whitelists_visual_notes_and_excludes_execution_even_if_supplied(self):
        from lumine2_client.planner.context import GameContext
        ctx=GameContext(self.config,[{'round_id':1,'time':time.time(),'state_delta':[],
            'plan':'到桥边看看','execution':{'key_slices':{'w':6}},'assessment':{'outcome':'no_effect'},
            'contract':{'expected':'goal'},'say':None,'evidence_frame':'old'}])
        request,_=ctx.build(scope='save',goal='原目标',constraints=[],guidance={
            'text':'到桥边看看','issued_at':10,'execution':{'key_slices':{'w':6}},'contract':{'skill':'map'}},
            frames=[],messages=[],memories=[],now=time.time())
        text=json.dumps(request['input'],ensure_ascii=False)
        for forbidden in ('execution','key_slices','contract','assessment','capabilities','not_followed'):
            self.assertNotIn(forbidden,text)
        self.assertIn('到桥边看看',text)

    def test_actor_disconnect_closes_planner_and_invalidates_actions(self):
        from lumine2_client.model.inference import infer_action
        from lumine2_client.planner.learning import GOAL_MARKER
        h=self.make_harness();h._round()
        def disconnect(*args,**kwargs):raise ConnectionError('offline actor disconnect')
        model=SimpleNamespace(complete=disconnect,last_request_timing=None)
        _,_,row=infer_action(model,object(),'goal',{'role':'system','content':GOAL_MARKER},0,
                             lambda _:None,lambda _:('',[]),planner=h)
        self.assertIn('error',row);self.assertTrue(h.closed.is_set())
        self.assertEqual(h.fatal_error,'actor_connection_failed')
        with self.assertRaises(RuntimeError):h.check()

    def test_bad_actor_message_is_retryable_without_peer_fault(self):
        from lumine2_client.model.inference import infer_action
        from lumine2_client.model.client import ModelReplyError
        from lumine2_client.planner.learning import GOAL_MARKER
        h=self.make_harness();h._round()
        def invalid(*args,**kwargs):raise ModelReplyError('empty generated message')
        model=SimpleNamespace(complete=invalid,last_request_timing=None)
        _,_,row=infer_action(model,object(),'goal',{'role':'system','content':GOAL_MARKER},0,
                             lambda _:None,lambda _:('',[]),planner=h)
        self.assertEqual(row['error_phase'],'parse');self.assertTrue(row['retryable'])
        self.assertIsNone(h.fatal_error);self.assertFalse(h.closed.is_set())

    def test_idle_actor_health_disconnect_stops_before_next_planner_request(self):
        h=self.make_harness()
        h.last_actor_reply=h.last_actor_probe=time.monotonic()-10
        def disconnect():raise ConnectionError('offline probe')
        h.actor_probe=disconnect;h._loop()
        self.assertTrue(h.closed.is_set())
        self.assertEqual(h.fatal_error,'actor_connection_failed')

    def test_both_peers_must_complete_startup(self):
        h=self.make_harness();h.thread=SimpleNamespace(is_alive=lambda:True)
        h.started_monotonic=time.monotonic()-100
        with self.assertRaises(RuntimeError):h.check()
        self.assertEqual(h.fatal_error,'peer_startup_timeout')
        h.thread=None

    def test_no_update_does_not_stop_actor_or_back_off_normal_visual_cadence(self):
        h=self.make_harness(lambda _:wire(decision(text=None)))
        h._round();h._round();h.check()
        self.assertIsNotNone(h.snapshot(0));self.assertIsNone(h.fatal_error)
        self.assertEqual(h.config.interval_seconds,4)
        self.assertEqual(h.config.reasoning_effort,'none')

    def test_model_validation_errors_beyond_old_limit_keep_retrying(self):
        seen=[]
        def invalid(request):
            seen.append(json.loads(request['input'][1]['content'][0]['text'])['last_output_error'])
            return wire({'invalid':'model decision'})
        h=self.make_harness(invalid,interval_seconds=.01,startup_timeout_seconds=.05)
        h.actor_probe=lambda:None;h.last_actor_probe=h.last_actor_reply=time.monotonic()-10
        h.start();deadline=time.monotonic()+2
        while len(seen)<4 and time.monotonic()<deadline:time.sleep(.01)
        self.assertGreaterEqual(len(seen),4)
        h.check()
        self.assertIsNone(h.fatal_error);self.assertFalse(h.closed.is_set())
        self.assertTrue(h.planner_connected and h.actor_connected)
        self.assertIsNone(seen[0])
        self.assertTrue(seen[-1])

    def test_old_stop_config_is_accepted_without_restoring_stop_policy(self):
        path=self.root/'old-config.json'
        path.write_text(json.dumps({'max_model_pause_seconds':90,'repeated_failure_limit':3,
                                    'repeated_failure_window_seconds':180}))
        cfg=PlannerConfig.load(path)
        self.assertNotIn('replan_after_seconds',cfg.public())
        self.assertNotIn('repeated_failure_limit',cfg.public())

    def test_provider_disconnect_closes_both_peers(self):
        def failed(_):raise ProviderFailure('offline-disconnect')
        h=self.make_harness(failed); h.start()
        self.assertTrue(h.closed.wait(2))
        with self.assertRaises(RuntimeError):h.check()
        self.assertEqual(h.fatal_error,'planner_connection_failed')

    def test_worker_exit_is_not_a_healthy_idle_container(self):
        h=self.make_harness(); h.thread=SimpleNamespace(is_alive=lambda:False,join=lambda **_:None)
        with self.assertRaises(RuntimeError):h.check()
        self.assertEqual(h.fatal_error,'planner_worker_exited')

    def test_manual_pause_stops_requests_and_resume_wakes(self):
        count=[]
        h=self.make_harness(lambda _:(count.append(1) or wire(decision())),interval_seconds=.05)
        h.pause();h.start();time.sleep(.15);self.assertEqual(count,[])
        h.pause(False)
        deadline=time.monotonic()+2
        while not count and time.monotonic()<deadline:time.sleep(.01)
        self.assertTrue(count)


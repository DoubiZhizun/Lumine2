"""Offline tests only: no real API key, model service, VM or game input."""
import base64
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from lumine2_client.planner.config import PlannerConfig
from lumine2_client.planner.context import GameContext
from lumine2_client.planner.harness import PlannerHarness
from lumine2_client.planner.protocol import parse_response, validate_decision
from lumine2_client.planner.store import PlannerStore


def decision(text="沿主路前进；出现剧情后等待。", say=None):
    return {"state_delta":[], "instruction":text, "say":say, "memory":[]}


def wire(value):
    return {"response": {"status": "completed", "output": [{"type": "message", "content": [
        {"type": "output_text", "text": json.dumps(value, ensure_ascii=False)}]}], "usage": {"input_tokens": 42}},
            "transport": {"http_ms": 1}, "stream_events": []}


class FakeProvider:
    def __init__(self, callback=None): self.callback = callback
    def infer(self, request, request_id, cancelled):
        return self.callback(request) if self.callback else wire(decision())
    def close(self): pass


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.config = PlannerConfig(port=0)
        self.token = "offline-interface-token-1234567890"
        self.harness = None

    def tearDown(self):
        if self.harness: self.harness.close()
        self.tmp.cleanup()

    def make_harness(self, callback=None, **options):
        self.harness = PlannerHarness(replace(self.config, **options), self.root, scope="genshin/test-save",
                                     goal="推进主线", provider=FakeProvider(callback), actor_session_id="actor-test", api_token=self.token)
        self.observe()
        return self.harness

    def observe(self, index=0):
        self.harness.observe(base64.b64encode(b"exact-model-image").decode(), index, captured_at=time.time())

    def test_optional_speech_and_local_schema_validation(self):
        self.assertIsNone(validate_decision(decision())["say"])
        self.assertEqual(validate_decision(decision(text="走"*32))["instruction"], "走"*32)
        with self.assertRaises(ValueError): validate_decision(decision(text="走"*33))
        for invalid in (decision(text="长"*80), {**decision(text=None), "pause": True},
                        {**decision(), "say": "x"*61}, {**decision(), "extra": True}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError): validate_decision(invalid)
        with self.assertRaises(ValueError): parse_response({"status": "incomplete", "output": []})

    def test_guidance_only_injected_once_and_keep_never_repeats(self):
        h = self.make_harness()
        h._round()
        snap = h.snapshot(0)
        self.assertTrue(snap["inject"])
        h.injected(snap, 0)
        self.assertFalse(h.snapshot(39)["inject"])
        self.assertFalse(h.snapshot(40)["inject"])
        self.assertFalse(h.snapshot(4000)["inject"])
        h.reset_injection()
        self.assertFalse(h.snapshot(4001)["inject"])
        h.provider = FakeProvider(lambda _: wire(decision(text=None)))
        h._round()
        self.assertEqual(h.snapshot(41)["plan_version"], snap["plan_version"])
        self.assertFalse(any(x["kind"] == "speech" for x in h.store.events()))

    def test_goal_change_during_request_discards_old_result_and_requeues_messages(self):
        h = self.make_harness()
        h.message("guide", "向城门走")
        def reply(_):
            h.message("new-goal", "来找我组队", "goal")
            return wire(decision())
        h.provider = FakeProvider(reply)
        h._round()
        self.assertIsNone(h.snapshot(1)['text'])
        self.assertEqual(h.snapshot(1)['guidance_mode'], 'autonomous')
        self.assertEqual(h.store.rounds()[0]["status"], "discarded")
        self.assertEqual([m["message_id"] for m in h.store.pending_messages()], ["guide", "new-goal"])

    def test_idempotent_message_pause_and_restart_do_not_restore_actions(self):
        h = self.make_harness()
        a = h.message("goal", "寻找队友", "goal")
        revision = h.revision
        b = h.message("goal", "寻找队友", "goal")
        self.assertEqual(a["seq"], b["seq"])
        self.assertEqual(h.revision, revision)
        h._round()
        h.pause()
        self.assertIsNone(h.snapshot(1))
        h.pause(False)
        self.assertIsNone(h.snapshot(1)['text'])
        h.close(); self.harness = None
        restored = self.make_harness()
        self.assertEqual(restored.goal, "寻找队友")
        self.assertIsNone(restored.snapshot(1)['text'])

    def test_exact_request_restore_and_count_retention_keep_dependencies(self):
        config = replace(self.config, round_limit=2)
        store = PlannerStore(self.root, config)
        try:
            ids = []
            for i in range(4):
                image = base64.b64encode(f"image-{i}".encode()).decode()
                request = {"input": [{"type": "input_image", "image_url": "data:image/jpeg;base64,"+image}], "history": ["actual history"]}
                rid, _ = store.begin_round("run", request, [])
                store.finish_round(rid, "accepted", wire(decision()), {"expected": i})
                store.prune(); ids.append(rid)
                self.assertEqual(store.round(rid, hydrate=True)["request"], request)
            self.assertIsNone(store.round(ids[0]))
            self.assertEqual(len(list(store.assets.iterdir())), 2)
            for row in store.rounds():
                self.assertIn("data:image/jpeg;base64,", store.round(row["id"], hydrate=True)["request"]["input"][0]["image_url"])
        finally: store.close()

    def test_failed_round_retains_response_and_pending_user_input(self):
        h = self.make_harness(lambda _: wire({**decision(), "say": "x"*100}))
        h.message("message", "不要采集")
        with self.assertRaises(ValueError): h._round()
        row = h.store.round(h.store.rounds()[0]["id"])
        self.assertEqual(row["status"], "failed")
        self.assertIsNotNone(row["response"])
        self.assertEqual(h.store.pending_messages()[0]["message_id"], "message")

    def test_context_preserves_pinned_intent_and_labels_history(self):
        config = replace(self.config, context_text_bytes=2000)
        ctx = GameContext(config)
        for i in range(12):
            ctx.accept(i, time.time(), {**decision(), "state_delta": [{"kind": "inference", "text": "可能绕圈"*20}]}, "old-frame")
        request, stats = ctx.build(scope="save", goal="用户原文", constraints=["不花原石"], guidance=None,
                                  frames=[], messages=[{"seq": 1, "kind": "chat", "text": "你好"}], memories=[], now=time.time())
        self.assertLessEqual(stats["context_utf8_bytes"], 2000)
        text = json.dumps(request, ensure_ascii=False)
        self.assertIn("用户原文", text); self.assertIn("不花原石", text); self.assertIn("你好", text)

    def test_http_auth_message_dedup_and_sse_replay(self):
        from lumine2_client.planner.web import PlannerHTTP
        h = self.make_harness()
        h.http = PlannerHTTP(h); h.http.start()
        base = f"http://127.0.0.1:{h.http.server.server_port}"
        with self.assertRaises(HTTPError) as denied: urlopen(base+"/v1/state", timeout=2)
        self.assertEqual(denied.exception.code, 401)
        headers = {"Authorization": "Bearer "+self.token, "Content-Type": "application/json"}
        payload = json.dumps({"message_id": "http-test", "text": "你好", "kind": "chat"}).encode()
        results = []
        for _ in range(2):
            with urlopen(Request(base+"/v1/messages", data=payload, headers=headers), timeout=2) as r:
                results.append(json.load(r))
        self.assertEqual(results[0]["seq"], results[1]["seq"])
        with urlopen(Request(base+"/v1/events?after=0", headers=headers), timeout=2) as r:
            lines = []
            for _ in range(30):
                lines.append(r.readline().decode())
                if any("event: message_received" in line for line in lines): break
            self.assertTrue(any("event: snapshot" in line for line in lines))
            self.assertTrue(any("event: message_received" in line for line in lines))
        bad_headers = {**headers, "Origin": "http://unrelated.example"}
        with self.assertRaises(HTTPError) as denied:
            urlopen(Request(base+"/v1/pause", data=b"{}", headers=bad_headers), timeout=2)
        self.assertEqual(denied.exception.code, 403)

    def test_fault_outbox_is_durable_and_does_not_include_game_content(self):
        h = self.make_harness()
        h.fault("test_failure", {"error_type": "TimeoutError"})
        pending = h.store.pending_faults()
        self.assertEqual(len(pending), 1)
        self.assertNotIn("推进主线", encoded_event := json.dumps(pending[0]))
        self.assertNotIn(self.token, encoded_event)
        self.assertIsNone(h.snapshot(0))

    def test_memory_evidence_survives_round_ring_and_offline_export_restores_input(self):
        from lumine2_client.planner.__main__ import inspect
        h = self.make_harness(round_limit=1)
        h.provider = FakeProvider(lambda _: wire({**decision(), 'memory': [
            {'kind': 'experience', 'text': '右侧道路曾绕回原路', 'confidence': 'observed'}]}))
        h._round()
        self.assertTrue(h.store.flush())
        first = h.store.rounds()[0]['id']
        old_assets = {p.name for p in h.store.assets.iterdir()}
        h.last_sample = -float('inf')
        h.observe(base64.b64encode(b'new-image').decode(), 1)
        h.provider = FakeProvider()
        h._round()
        self.assertTrue(h.store.flush())
        self.assertIsNone(h.store.round(first))
        self.assertTrue(old_assets <= {p.name for p in h.store.assets.iterdir()})
        latest = h.store.rounds()[0]['id']
        exported = inspect(self.root, round_id=latest, export=self.root/'incident')
        self.assertTrue((Path(exported['directory'])/'round.json').is_file())
        self.assertIn('data:image/jpeg;base64,', json.dumps(inspect(self.root, round_id=latest, hydrate=True)))

    def test_actor_runs_before_guidance_then_injects_and_obeys_manual_pause(self):
        from lumine2_client.model.inference import infer_action
        h = self.make_harness()
        calls = []
        options = []
        def complete(messages, **kwargs):
            calls.append(messages)
            options.append(kwargs)
            return 'action'
        model = SimpleNamespace(complete=complete, mode='instant', last_reasoning_context=None, last_request_timing=None)
        encode = lambda _: base64.b64encode(b'frame').decode()
        parse = lambda _: ('', [((0, 0, 0), [])])
        from lumine2_client.planner.learning import GOAL_MARKER
        args = (model, object(), 'test', {'role': 'system', 'content': GOAL_MARKER}, 0, encode, parse)
        _, action, row = infer_action(*args, planner=h)
        self.assertTrue(action)
        self.assertEqual(row['planner']['guidance_mode'], 'autonomous')
        self.assertNotIn('external_thought', options[0])
        h._round()
        _, action, row = infer_action(*args, planner=h)
        self.assertTrue(action)
        from lumine2_client.planner.learning import FOLLOW_INSTRUCTIONS
        self.assertEqual(calls[0][0]['content'], FOLLOW_INSTRUCTIONS)
        self.assertEqual(options[1]['external_thought']['text'], decision()['instruction'])
        self.assertEqual(calls[0][1]['content'][0]['type'], 'image_url')
        def late(messages, **kwargs):
            h.pause()
            return 'action'
        model.complete = late
        _, action, row = infer_action(*args, planner=h)
        self.assertFalse(action); self.assertTrue(row['planner_result_discarded'])

    def test_no_update_retains_instruction_without_ttl_or_reinjection(self):
        h=self.make_harness();h._round();old=h.snapshot(0);h.injected(old,0)
        h.plan=replace(h.plan,issued_at=time.time()-1000)
        h.provider=FakeProvider(lambda _:wire(decision(text=None)))
        h._round()
        self.assertEqual(h.snapshot(1000)['text'],old['text'])
        self.assertFalse(h.snapshot(1000)['inject'])
        self.assertTrue(h.current(old))
        self.assertEqual(h.store.rounds()[0]['status'],'accepted')

    def test_new_guidance_during_inference_is_only_consumed_next_turn(self):
        from lumine2_client.model.inference import infer_action
        from lumine2_client.planner.learning import GOAL_MARKER
        h = self.make_harness()
        calls = []
        def complete(messages, **kwargs):
            calls.append(kwargs)
            if len(calls) == 1: h._round()
            return 'action'
        model = SimpleNamespace(complete=complete, last_reasoning_context=None, last_request_timing=None)
        def call(index):
            return infer_action(model, object(), 'test', {'role':'system', 'content':GOAL_MARKER},
                                index, lambda _:None, lambda _:('', [((0,0,0),['w'])]), planner=h)
        _, action, row = call(0)
        self.assertTrue(action)
        self.assertNotIn('planner_result_discarded', row)
        self.assertNotIn('external_thought', calls[0])
        _, action, _ = call(1)
        self.assertTrue(action)
        self.assertEqual(calls[1]['external_thought']['text'], decision()['instruction'])
        snap = h.snapshot(1)
        h.provider = FakeProvider(lambda _:wire(decision(text='关闭地图')))
        h._round()
        h.guard(snap)  # An in-flight input batch also survives a new instruction.

    def test_no_update_without_any_guidance_keeps_actor_autonomous(self):
        h = self.make_harness(lambda _:wire(decision(text=None)))
        h._round()
        self.assertEqual(h.snapshot(0)['guidance_mode'], 'autonomous')
        self.assertFalse(h.snapshot(0)['inject'])
        self.assertTrue(h.current(h.snapshot(0)))

    def test_pending_deepseek_network_request_does_not_block_actor(self):
        from lumine2_client.model.inference import infer_action
        from lumine2_client.planner.learning import GOAL_MARKER
        entered, release, acted = threading.Event(), threading.Event(), threading.Event()
        def slow(_):
            entered.set()
            if not release.wait(3): raise RuntimeError('test did not release provider')
            return wire(decision())
        h=self.make_harness(slow)
        worker=threading.Thread(target=h._round)
        model=SimpleNamespace(complete=lambda *a,**k:(acted.set() or 'action'),
                              last_reasoning_context=None,last_request_timing=None)
        actor=threading.Thread(target=lambda:infer_action(model,object(),'goal',
            {'role':'system','content':GOAL_MARKER},0,lambda _:None,
            lambda _:('',[((0,0,0),['w'])]),planner=h))
        worker.start()
        try:
            self.assertTrue(entered.wait(1));actor.start()
            self.assertTrue(acted.wait(1), 'actor waited for DeepSeek transport')
        finally:
            release.set();worker.join(2)
            if actor.ident is not None:actor.join(2)
        self.assertTrue(h.snapshot(1)['inject'])

    def test_memory_confidence_is_model_authored_without_automatic_promotion(self):
        item={'kind':'knowledge','text':'桥边道路可通往任务位置','confidence':'observed'}
        h=self.make_harness(lambda _:wire({**decision(text=None),'memory':[item]}))
        h._round()
        rows=h.store.recall(h.scope,'桥边道路任务')
        self.assertEqual(rows[0]['confidence'],'observed')
        self.assertIsNone(h.store.state('learning_v1'))

    def test_delivered_hint_is_not_repeated_after_malformed_actor_action(self):
        from lumine2_client.model.inference import infer_action
        from lumine2_client.planner.learning import GOAL_MARKER
        h = self.make_harness(); h._round(); calls = []
        model = SimpleNamespace(complete=lambda messages, **kwargs:(calls.append(kwargs) or 'bad action'),
                                last_reasoning_context=None, last_request_timing=None)
        def invalid(_): raise ValueError('invalid generated action')
        for index in range(2):
            _, _, row = infer_action(model, object(), 'goal', {'role':'system', 'content':GOAL_MARKER},
                                    index, lambda _:None, invalid, planner=h)
            self.assertEqual(row['error_phase'], 'parse')
            h.reset_injection()
        self.assertIn('external_thought', calls[0])
        self.assertNotIn('external_thought', calls[1])

    def test_changing_external_plan_keeps_system_and_does_not_repeat_each_frame(self):
        from lumine2_client.model.inference import infer_action
        from lumine2_client.planner.learning import GOAL_MARKER, FOLLOW_INSTRUCTIONS
        h=self.make_harness();h._round();calls=[]
        model=SimpleNamespace(complete=lambda messages, **kwargs:(calls.append((messages,kwargs)) or 'action'),
                              last_reasoning_context=None,last_request_timing=None)
        def call(index):
            return infer_action(model,object(),'goal',{'role':'system','content':GOAL_MARKER},index,
                                lambda _:None,lambda _:('',[((0,0,0),[])]),planner=h)
        call(0);call(1)
        self.assertIn('external_thought',calls[0][1]);self.assertNotIn('external_thought',calls[1][1])
        h.plan=replace(h.plan,version=h.plan.version+1,text='关闭地图')
        call(2)
        self.assertEqual(calls[2][1]['external_thought']['text'],'关闭地图')
        self.assertEqual({messages[0]['content'] for messages, _ in calls},{FOLLOW_INSTRUCTIONS})
        self.assertTrue(all('text' not in part for messages,_ in calls for part in messages[-1]['content']))

    def test_relevant_old_memory_image_can_return_to_model_context(self):
        h = self.make_harness(round_limit=1)
        h.provider = FakeProvider(lambda _: wire({**decision(), 'memory': [
            {'kind': 'experience', 'text': '主线右侧道路曾绕回原路', 'confidence': 'observed'}]}))
        h._round()
        self.assertTrue(h.store.flush())
        h.frames.clear()
        h.last_sample = -float('inf')
        h.observe(base64.b64encode(b'new-scene').decode(), 10)
        h.provider = FakeProvider()
        h._round()
        request = h.store.round(h.store.rounds()[0]['id'])['request']
        self.assertIn('long_term_memory_evidence', json.dumps(request))

    def test_too_small_image_budget_refuses_without_deleting_latest_evidence(self):
        store = PlannerStore(self.root, replace(self.config, artifact_bytes=1))
        try:
            request = {'image': 'data:image/jpeg;base64,' + base64.b64encode(b'too-large').decode()}
            rid, _ = store.begin_round('run', request, [])
            store.finish_round(rid, 'accepted', {}, {})
            with self.assertRaises(OSError): store.prune()
            self.assertEqual(store.round(rid, hydrate=True)['request'], request)
        finally: store.close()

    def test_action_guard_releases_input_on_mid_batch_pause(self):
        from lumine2_client.run import _execute_batch
        h = self.make_harness()
        h._round()
        snap = h.snapshot(0)
        class Game:
            action_duration = 1/30
            active_keys = {'w'}
            released = False
            def _execute_no_op_action(self): self.active_keys.clear(); self.released = True
            def step(self, action, keep_inputs=None, on_slice=None, on_batch_complete=None):
                self.control_guard()
                h.pause()
                self.control_guard()
        game, timing = Game(), {'observation_index': 0}
        _execute_batch(game, [((0, 0, 0), ['w'])]*6, timing, set(), control_guard=lambda: h.guard(snap))
        self.assertTrue(game.released); self.assertFalse(game.active_keys)
        self.assertTrue(timing['control_interrupted'])

    def test_actual_actor_transport_sets_action_only_with_server_reasoning(self):
        from lumine2_client.model.client import ModelClient
        client = ModelClient('http://127.0.0.1:8000/v1/chat/completions', 'Lumine2')
        client.server_reasoning = True
        client.force_action_only = True
        reply = {'choices': [{'message': {'content': '<|action_start|>0 0 0<|action_end|>'}}]}
        response = SimpleNamespace(raise_for_status=lambda: None, headers={}, content=json.dumps(reply).encode())
        with patch.object(client, '_request', return_value=response) as request:
            client.complete([{'role': 'system', 'content': 'fixed'}, {'role': 'user', 'content': []}], observation_index=42)
        payload = json.loads(request.call_args.kwargs['data'])
        self.assertIs(payload['action_only'], True)
        self.assertIs(payload['include_reasoning_context'], False)
        self.assertEqual(payload['messages'][-1]['observation_index'], 42)
        self.assertEqual(client.mode, 'instant')
        client.close()

    def test_stream_transport_keeps_returned_reasoning_and_partial_failures(self):
        from lumine2_client.planner.provider import DeepSeekProvider, ProviderFailure
        provider = DeepSeekProvider(self.config, 'offline-test-key')
        value = wire(decision())['response']
        value['output'].insert(0, {'type': 'reasoning', 'summary': [{'text': 'returned reasoning'}]})
        class Response:
            status_code = 200
            def __enter__(self): return self
            def __exit__(self, *_): pass
            def iter_lines(self, **kwargs):
                yield b'data: '+json.dumps({'type': 'response.reasoning_text.delta', 'delta': 'returned reasoning'}).encode()
                yield b'data: '+json.dumps({'type': 'response.completed', 'response': value}).encode()
        with patch.object(provider.session, 'post', return_value=Response()):
            result = provider.infer({'stream': True}, 'id', threading.Event())
        self.assertEqual(parse_response(result['response']), decision())
        self.assertIn('returned reasoning', json.dumps(result))
        self.assertNotIn('offline-test-key', json.dumps(result))
        class Partial(Response):
            def iter_lines(self, **kwargs): yield b'data: {"type":"response.output_text.delta","delta":"partial"}'
        with patch.object(provider.session, 'post', return_value=Partial()), self.assertRaises(ProviderFailure) as failed:
            provider.infer({'stream': True}, 'id', threading.Event())
        self.assertIn('partial', json.dumps(failed.exception.evidence))
        provider.close()

    def test_worker_runs_without_subscribers_and_controls_are_reversible(self):
        ready = threading.Event()
        h = self.make_harness(lambda _: (ready.set() or wire(decision())), interval_seconds=.05)
        h.start()
        self.assertTrue(ready.wait(2))
        deadline = time.monotonic()+2
        while h.snapshot(0) is None and time.monotonic() < deadline: time.sleep(.01)
        self.assertIsNotNone(h.snapshot(0))
        h.pause()
        h.set_constraints(['不消耗原石'])
        self.assertIsNone(h.snapshot(0))
        h.set_constraints([])
        self.assertEqual(h.constraints, [])

    def test_evidence_disk_failure_does_not_gate_plans_or_inbox(self):
        h = self.make_harness()
        self.assertTrue(h.store.flush())
        writer = h.store.evidence
        self.assertIsNotNone(writer.store)
        with patch.object(writer.store, '_asset', side_effect=OSError('disk full')):
            h.message('guidance', '前往任务入口')
            h._round()
            self.assertTrue(h.store.flush())
            self.assertIsNotNone(writer.error)
        h.check()
        self.assertIsNotNone(h.snapshot(0))
        self.assertEqual(h.store.messages()[0]['status'], 'completed')
        h.message('second', '改去城门')
        h._round()
        h.check()
        self.assertIsNotNone(h.snapshot(1))
        self.assertTrue(all(m['status'] == 'completed' for m in h.store.messages()))

    def test_evidence_queue_and_feedback_overflow_are_silent(self):
        h = self.make_harness()
        self.assertTrue(h.store.flush())
        h.store.evidence.byte_limit = 1
        h._round()
        snapshot = h.snapshot(0)
        self.assertIsNotNone(snapshot)
        h.feedback = __import__('queue').Queue(maxsize=1)
        h.execution(snapshot, 0, 'executed')
        h.execution(snapshot, 1, 'executed')
        h.check()
        self.assertTrue(h.current(snapshot))
        self.assertGreater(h.store.evidence.dropped, 0)

    def test_state_mirror_failure_keeps_live_guidance_and_marks_volatile_ack(self):
        h = self.make_harness()
        disk = h.store.functional.disk
        self.assertIsNotNone(disk)
        with patch.object(disk, 'enqueue_message', side_effect=OSError('disk full')):
            row = h.message('goal', '来找队友', 'goal')
        self.assertFalse(row['persisted'])
        self.assertFalse(h.state()['state_persistent'])
        self.assertEqual(h.goal, '来找队友')
        h._round()
        h.check()
        self.assertIsNotNone(h.snapshot(0))


if __name__ == "__main__": unittest.main()

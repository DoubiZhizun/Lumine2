"""Offline behavioral checks for cognition and the native thought feed."""
import base64
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from lumine2_client.planner.config import PlannerConfig
from lumine2_client.planner.harness import PlannerHarness
from lumine2_client.planner.protocol import parse_response
from lumine2_client.planner.stateful import validate_decision
from lumine2_client.planner.provider import DeepSeekProvider, PlannerDeadlineExceeded, ProviderFailure


def decision(**kwargs):
    return {
        **dict(state_delta=[],state=None,beliefs=[],instruction=None,say=None,memory=[]),**kwargs}


def wire(value):
    return {'response':{'status':'completed','output':[{'type':'message','content':[
        {'type':'output_text','text':json.dumps(value,ensure_ascii=False)}]}],
        'usage':{'input_tokens':200,'output_tokens':50,'output_tokens_details':{'reasoning_tokens':0}}},'transport':{'http_ms':1}}


class Provider:
    def __init__(self):self.callback=lambda request:wire(decision())
    def infer(self,request,request_id,cancelled):return self.callback(request)
    def close(self):pass


class StatefulTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.cfg=PlannerConfig(port=0,decision_mode='stateful',actor_mode='adaptive',image_limit=2)
        self.provider=Provider()
        self.h=self.make()

    def make(self):
        h=PlannerHarness(self.cfg,Path(self.tmp.name),scope='offline-game',goal='用户原文目标',
                         provider=self.provider,actor_session_id='actor-test',api_token='offline-only-token-1234567890')
        h.observe(base64.b64encode(b'image').decode(),0,captured_at=time.time())
        return h

    def tearDown(self):
        self.h.close();self.tmp.cleanup()

    def request(self):
        return self.h.store.round(self.h.store.rounds()[0]['id'],hydrate=True)['request']

    def test_optional_updates_keep_existing_state(self):
        state={'situation':'尚未确认有汤','focus':'检查库存','plan':['查看食物页'],'unknowns':['是否已有汤']}
        self.provider.callback=lambda r:wire(decision(state=state))
        self.h._round()
        self.provider.callback=lambda r:wire(decision())
        self.h._round()
        self.assertEqual(self.h.state()['cognition']['state'],state)
        self.h.close();self.h=self.make()
        self.assertEqual(self.h.state()['cognition']['state'],state)
        self.assertIsNone(self.h.snapshot(1)['text'])

    def test_same_id_replaces_and_retracts_memory_without_recalling_it(self):
        note={'id':'soup','kind':'knowledge','text':'送汤前先做汤','status':'tentative','evidence':['current']}
        self.provider.callback=lambda r:wire(decision(memory=[note]))
        self.h._round()
        note={**note,'text':'需先核实汤的要求','status':'observed'}
        self.h._round()
        self.assertEqual(len(self.h.cognition.value['memory']),1)
        self.assertEqual(self.h.cognition.value['memory'][0]['text'],note['text'])
        note={**note,'text':'','status':'retracted'}
        self.h._round()
        self.assertEqual(self.h.cognition.recall('汤'),[])
        self.assertEqual(self.h.cognition.value['memory'][0]['status'],'retracted')
        self.assertEqual(len([e for e in self.h.store.events() if e['kind']=='cognition_updated']),3)

    def test_invalid_reference_does_not_publish_or_change_cognition(self):
        self.provider.callback=lambda r:wire(decision(instruction='我先查看背包',beliefs=[
            {'id':'soup','text':'汤已做好','status':'observed','evidence':['invented-frame']}]))
        before=deepcopy(self.h.cognition.value)
        with self.assertRaises(ValueError):self.h._round()
        self.assertEqual(self.h.cognition.value,before)
        self.assertIsNone(self.h.snapshot(1)['text'])
        self.assertEqual(self.h.store.rounds()[0]['status'],'failed')

    def test_native_thoughts_incremental_and_external_prefills_excluded(self):
        self.h.observe_thought('我先寻找锅',0)
        self.h.observe_thought('我先返回NPC',0,source='external_planner')
        self.h._round()
        current=json.loads(self.request()['input'][1]['content'][0]['text'])
        self.assertEqual([x['text'] for x in current['actor_thoughts']],['我先寻找锅'])
        self.h._round()
        current=json.loads(self.request()['input'][1]['content'][0]['text'])
        self.assertEqual(current['actor_thoughts'],[])
        self.assertEqual(self.h.actor_thought_sequence,1)

    def test_thought_arriving_during_request_is_kept_for_next_round(self):
        self.h.observe_thought('before',0)
        def callback(request):
            self.h.observe_thought('during',1)
            return wire(decision())
        self.provider.callback=callback
        self.h._round()
        self.provider.callback=lambda r:wire(decision())
        self.h._round()
        current=json.loads(self.request()['input'][1]['content'][0]['text'])
        self.assertEqual([x['text'] for x in current['actor_thoughts']],['during'])

    def test_failed_request_does_not_consume_thoughts_or_user_messages(self):
        self.h.observe_thought('还没做汤',0)
        self.h.message('hello','用户消息','chat')
        self.provider.callback=lambda r:wire({**decision(),'extra':1})
        with self.assertRaises(ValueError):self.h._round()
        self.assertEqual(self.h.actor_thought_cursor,0)
        self.assertEqual(len(self.h.store.pending_messages()),1)

    def test_goal_change_during_request_discards_all_state_updates(self):
        def callback(request):
            self.h.message('new','新用户目标','goal')
            return wire(decision(instruction='我先查看背包',beliefs=[
                {'id':'old','text':'旧目标判断','status':'tentative','evidence':[]}]))
        self.provider.callback=callback
        self.h._round()
        self.assertEqual(self.h.cognition.value['beliefs'],[])
        self.assertIsNone(self.h.snapshot(1)['text'])
        self.assertEqual(self.h.store.rounds()[0]['status'],'discarded')

    def test_context_has_one_history_and_no_action_receipts(self):
        self.provider.callback=lambda r:wire(decision(state_delta=[{'kind':'inference','text':'可能缺汤'}]))
        self.h._round();self.h._round()
        request=self.request();body=json.dumps(request,ensure_ascii=False)
        self.assertEqual(body.count('可能缺汤'),1)
        self.assertNotIn('visual_history',body)
        for forbidden in ['mouse_dx','input_receipt','completed_batches','actor_execution']:
            self.assertNotIn(forbidden,body)
        self.assertEqual(request['reasoning'],{'effort':'none'})
        self.assertEqual(request['tool_choice'],'none')

    def test_schema_bounds_and_zero_thinking_enforced(self):
        for invalid in [decision(instruction='长'*33),decision(beliefs=[
                {'id':'x','text':'x','status':'observed','evidence':[]},
                {'id':'x','text':'y','status':'tentative','evidence':[]}]),
                decision(state={'situation':'','focus':'','plan':['x']*5,'unknowns':[]})]:
            with self.assertRaises(ValueError):validate_decision(invalid)
        response=wire(decision())['response']
        response['usage']['output_tokens_details']['reasoning_tokens']=1
        with self.assertRaises(ValueError):parse_response(response,'stateful')
        self.assertEqual(replace(self.cfg,reasoning_effort='low').reasoning_effort,'low')
        with self.assertRaises(ValueError):replace(self.cfg,actor_mode='external')
        self.assertEqual(replace(self.cfg,interval_seconds=2).interval_seconds,2)

    def test_low_thinking_accepts_final_json_without_forwarding_reasoning(self):
        self.h.close()
        self.cfg=replace(self.cfg,reasoning_effort='low',max_output_tokens=4096)
        self.h=self.make()
        def callback(request):
            self.assertEqual(request['reasoning'],{'effort':'low'})
            self.assertEqual(request['max_output_tokens'],4096)
            result=wire(decision(instruction='我先确认任务类别'))
            result['response']['usage']['output_tokens_details']['reasoning_tokens']=600
            result['response']['output'].insert(0,{'type':'reasoning','content':[
                {'type':'reasoning_text','text':'private-planner-reasoning'}]})
            return result
        self.provider.callback=callback
        self.h._round()
        self.assertEqual(self.h.snapshot(1)['text'],'我先确认任务类别')
        self.assertEqual(self.h.actor_thought_sequence,0)
        self.h._round()
        self.assertNotIn('private-planner-reasoning',json.dumps(self.request()))

    def test_token_budget_exhaustion_keeps_state_and_unread_inputs(self):
        self.h.close();self.cfg=replace(self.cfg,reasoning_effort='low',max_output_tokens=4096);self.h=self.make()
        self.h.observe_thought('尚未确认任务类别',0)
        self.h.message('budget-message','核实当前任务','chat')
        before=deepcopy(self.h.cognition.value)
        result=wire(decision(instruction='不应交付'))
        result['response'].update(status='incomplete',incomplete_details={'reason':'max_output_tokens'})
        result['response']['usage']['output_tokens_details']['reasoning_tokens']=4096
        self.provider.callback=lambda r:result
        with self.assertRaisesRegex(ValueError,'incomplete'):self.h._round()
        self.assertEqual(self.h.cognition.value,before)
        self.assertEqual(self.h.actor_thought_cursor,0)
        self.assertEqual(len(self.h.store.pending_messages()),1)
        self.assertIsNone(self.h.snapshot(1)['text'])

    def test_stream_compute_deadline_preserves_partial_evidence(self):
        provider=DeepSeekProvider(self.cfg,'offline-test-key')
        class Stream:
            status_code=200
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def iter_lines(self,**kwargs):
                yield b'data: {"type":"response.reasoning_text.delta","delta":"partial"}'
                yield b'data: {"type":"response.in_progress"}'
        try:
            with patch.object(provider.session,'post',return_value=Stream()),patch(
                    'lumine2_client.planner.provider.time.monotonic',side_effect=[0,1,1.1,20,20.1]):
                with self.assertRaises(PlannerDeadlineExceeded) as expired:
                    provider.infer({'stream':True},'deadline-test',threading.Event())
            self.assertIn('partial',json.dumps(expired.exception.evidence))
            self.assertNotIn('offline-test-key',json.dumps(expired.exception.evidence))
        finally:provider.close()

    def test_compute_deadline_recovers_and_real_transport_failure_still_faults(self):
        self.h.config=replace(self.cfg,interval_seconds=.01,retry_max_interval_seconds=.02)
        recovered=threading.Event()
        calls=[]
        def callback(request):
            calls.append(1)
            if len(calls)==1:raise PlannerDeadlineExceeded('compute deadline',{'response':None})
            recovered.set()
            return wire(decision())
        self.provider.callback=callback
        self.h.start()
        self.assertTrue(recovered.wait(2))
        self.assertIsNone(self.h.fatal_error)
        self.assertFalse(self.h.closed.is_set())
        self.assertIsNotNone(self.h.snapshot(1))
        self.h.close();self.h=self.make()
        self.provider.callback=lambda request:(_ for _ in ()).throw(ProviderFailure('connection lost'))
        self.h.start()
        self.assertTrue(self.h.closed.wait(2))
        self.assertEqual(self.h.fatal_error,'planner_connection_failed')

    def test_slow_round_is_single_flight_and_actor_can_keep_observing(self):
        self.h.config=replace(self.cfg,interval_seconds=.01,retry_max_interval_seconds=.02)
        entered=threading.Event();release=threading.Event();calls=[]
        def callback(request):
            calls.append(1);entered.set()
            release.wait(2)
            return wire(decision())
        self.provider.callback=callback
        self.h.start()
        try:
            self.assertTrue(entered.wait(2))
            self.assertIsNotNone(self.h.snapshot(1))
            self.h.observe_thought('等待上层时继续自行导航',1)
            self.h.observe(base64.b64encode(b'new-image').decode(),1)
            time.sleep(.05)
            self.assertEqual(len(calls),1)
            self.assertEqual(self.h.actor_thought_sequence,1)
        finally:
            self.h.closed.set();release.set()

    def test_inference_feed_marks_only_native_thought_and_keeps_system_stable(self):
        from lumine2_client.model.inference import infer_action
        from lumine2_client.planner.learning import GOAL_MARKER
        calls=[]
        model=SimpleNamespace(complete=lambda messages,**options:(calls.append((messages,options)) or 'result'),
                              last_reasoning_context=None,last_request_timing=None)
        def infer():
            return infer_action(model,object(),'goal',{'role':'system','content':GOAL_MARKER},0,
                                lambda frame:None,lambda output:('我先确认库存',[((0,0,0),[])]),planner=self.h)
        thought,action,row=infer()
        self.assertEqual(row['reasoning_source'],'actor')
        self.assertEqual(self.h.actor_thought_sequence,1)
        self.provider.callback=lambda r:wire(decision(instruction='我先查看背包'))
        self.h._round()
        infer()
        self.assertEqual(self.h.actor_thought_sequence,1)
        self.assertEqual(calls[0][0][0],calls[1][0][0])
        self.assertNotIn('external_thought',calls[0][1])
        self.assertIn('external_thought',calls[1][1])


if __name__=='__main__':unittest.main()

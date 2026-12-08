"""Checkpoint continuation and request-scoped preemption, including a real stalled SSE socket."""
import base64
from copy import deepcopy
from dataclasses import replace
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
import unittest

from lumine2_client.planner.config import PlannerConfig
from lumine2_client.planner.harness import PlannerHarness
from lumine2_client.planner.protocol import parse_response
from lumine2_client.planner.provider import DeepSeekProvider,PlannerRequestCancelled
from test_stateful_planner import Provider,decision,wire


def note(question='核对当前任务类型'):
    return {'question':question,'evidence':['画面有章节标题'],'hypotheses':['可能是角色任务'],
            'contradictions':[],'next_check':'查看任务分类再决定路线'}


def answer(**values):
    return decision(**{'workspace':None,**values})


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.cfg=PlannerConfig(port=0,decision_mode='workspace',actor_mode='adaptive',image_limit=2,max_output_tokens=2560)
        self.provider=Provider();self.provider.callback=lambda r:wire(answer())
        self.h=self.make()

    def make(self):
        h=PlannerHarness(self.cfg,Path(self.tmp.name),scope='offline-workpad',goal='推进用户目标',
                         provider=self.provider,actor_session_id='workpad-actor',api_token='offline-only-token-1234567890')
        h.observe(base64.b64encode(b'image').decode(),0,captured_at=time.time())
        return h

    def tearDown(self):
        self.h.close();self.tmp.cleanup()

    def request(self):
        return self.h.store.round(self.h.store.rounds()[0]['id'],hydrate=True)['request']

    def commit(self,value=None):
        self.provider.callback=lambda r:wire(answer(workspace=value or note()))
        self.h._round()

    def test_workspace_configuration_and_schema_boundaries(self):
        with self.assertRaises(ValueError):replace(self.cfg,reasoning_effort='low')
        self.assertEqual(parse_response(wire(answer(workspace=note()))['response'],'workspace')['workspace'],note())
        for invalid in [answer(workspace={'question':'missing fields'}),answer(workspace=note('x'*81)),
                        answer(workspace={**note(),'hypotheses':['x']*3})]:
            with self.assertRaises(ValueError):parse_response(wire(invalid)['response'],'workspace')
        response=wire(answer())['response'];response['usage']['output_tokens_details']['reasoning_tokens']=1
        with self.assertRaises(ValueError):parse_response(response,'workspace')

    def test_complete_checkpoint_is_persistent_and_guidance_stays_separate(self):
        self.commit()
        self.assertEqual(self.h.workpad['seq'],1)
        self.assertEqual(self.h.workpad['note'],note())
        self.assertEqual(self.h.store.state('workpad_v1'),self.h.workpad)
        self.assertEqual(self.h.store.state('cognition_v5'),self.h.cognition.value)
        self.assertIsNone(self.h.snapshot(1)['text'])
        self.h.close();self.h=self.make()
        self.assertEqual(self.h.workpad['note'],note())
        self.assertEqual(self.h.state()['schema_version'],6)

    def test_null_and_identical_workpad_keep_the_same_checkpoint(self):
        self.commit();before=deepcopy(self.h.workpad)
        self.provider.callback=lambda r:wire(answer());self.h._round()
        self.assertEqual(self.h.workpad,before)
        self.commit()
        self.assertEqual(self.h.workpad,before)

    def test_only_latest_workpad_is_carried_not_a_growing_chain(self):
        self.commit(note('OLD_STEP_NEVER_APPEND'))
        self.commit(note('CURRENT_STEP'))
        self.provider.callback=lambda r:wire(answer());self.h._round()
        request=self.request();body=json.dumps(request,ensure_ascii=False)
        self.assertNotIn('OLD_STEP_NEVER_APPEND',body)
        self.assertEqual(body.count('CURRENT_STEP'),1)
        self.assertEqual(request['reasoning'],{'effort':'none'})
        self.assertEqual(request['text']['format']['name'],'game_workpad_v6')
        self.assertNotIn('actor_execution',body)

    def test_incomplete_output_cannot_replace_last_checkpoint_or_consume_inputs(self):
        self.commit();before=deepcopy(self.h.workpad)
        self.h.observe_thought('待检查的新线索',1)
        self.h.message('incomplete-input','用户补充','chat')
        result=wire(answer(workspace=note('UNFINISHED'),instruction='不应发布'))
        result['response'].update(status='incomplete',incomplete_details={'reason':'max_output_tokens'})
        self.provider.callback=lambda r:result
        with self.assertRaises(ValueError):self.h._round()
        self.assertEqual(self.h.workpad,before)
        self.assertEqual(self.h.actor_thought_cursor,0)
        self.assertEqual(len(self.h.store.pending_messages()),1)
        self.assertIsNone(self.h.snapshot(2)['text'])

    def test_checkpoint_bundle_rolls_back_before_publishing_on_primary_store_failure(self):
        self.commit();before=deepcopy(self.h.cognition.value);pad=deepcopy(self.h.workpad)
        db=self.h.store.functional.live.db
        db.execute("CREATE TRIGGER reject_workpad BEFORE INSERT ON state WHEN NEW.key='workpad_v1' BEGIN SELECT RAISE(ABORT,'test interrupted transaction'); END")
        self.provider.callback=lambda r:wire(answer(workspace=note('NEW'),instruction='不应发布',
            state={'situation':'new','focus':'new','plan':[],'unknowns':[]}))
        with self.assertRaises(sqlite3.IntegrityError):self.h._round()
        self.assertEqual(self.h.store.state('cognition_v5'),before)
        self.assertEqual(self.h.store.state('workpad_v1'),pad)
        self.assertEqual(self.h.cognition.value,before)
        self.assertEqual(self.h.workpad,pad)
        self.assertIsNone(self.h.snapshot(2)['text'])

    def test_goal_change_clears_workpad_and_old_goal_is_not_resumed_after_restart(self):
        self.commit()
        self.h.message('goal-new','另一个目标','goal')
        self.assertIsNone(self.h.workpad)
        self.commit(note('NEW_GOAL_NOTE'))
        self.h.store.save_state('goal','回退期间另改的目标')
        self.h.close();self.h=self.make()
        self.assertIsNone(self.h.workpad)

    def test_fresh_actor_observations_do_not_preempt_a_request(self):
        entered=threading.Event();release=threading.Event();errors=[]
        def callback(request):
            entered.set();release.wait(2)
            return wire(answer())
        self.provider.callback=callback
        def run():
            try:self.h._round()
            except Exception as exc:errors.append(exc)
        worker=threading.Thread(target=run);worker.start()
        try:
            self.assertTrue(entered.wait(2));token=self.h.active_request
            self.h.observe_thought('新的原生思考',1)
            self.h.last_sample=-float('inf')
            self.h.observe(base64.b64encode(b'new-image').decode(),1)
            self.assertFalse(token.is_set())
            self.assertEqual(self.h.frames[-1]['observation_index'],1)
            self.assertIsNotNone(self.h.snapshot(1))
        finally:release.set();worker.join(2)
        self.assertFalse(worker.is_alive());self.assertEqual(errors,[])
        self.assertEqual(self.h.actor_thought_cursor,0)

    def test_superseded_completed_response_cannot_commit_and_duplicate_message_does_not_cancel(self):
        self.h.message('same-id','已知消息','chat');self.commit();before=deepcopy(self.h.workpad)
        def callback(request):
            token=self.h.active_request;epoch=self.h.planner_input_revision
            self.h.message('same-id','已知消息','chat')
            self.assertFalse(token.is_set());self.assertEqual(self.h.planner_input_revision,epoch)
            self.h.message('fresh-id','新的用户指导','chat')
            return wire(answer(workspace=note('STALE_RESULT'),instruction='不应发布'))
        self.provider.callback=callback
        snapshot=self.h.snapshot(1)
        with self.assertRaises(PlannerRequestCancelled):self.h._round()
        self.assertEqual(self.h.workpad,before)
        self.assertEqual(self.h.store.rounds()[0]['status'],'superseded')
        self.assertTrue(self.h.current(snapshot))
        self.assertFalse(self.h.closed.is_set())

    def test_user_chat_interrupts_a_stalled_real_sse_and_next_request_resumes_checkpoint(self):
        self.commit();self.h.actor_reply()
        first_open=threading.Event();second_seen=threading.Event();release_first=threading.Event();release_second=threading.Event()
        requests=[]
        class Handler(BaseHTTPRequestHandler):
            protocol_version='HTTP/1.1'
            def log_message(self,*args):pass
            def do_POST(handler):
                payload=json.loads(handler.rfile.read(int(handler.headers['Content-Length'])))
                requests.append(payload);first=len(requests)==1
                handler.send_response(200);handler.send_header('Content-Type','text/event-stream');handler.send_header('Connection','close');handler.end_headers()
                try:
                    if first:
                        handler.wfile.write(b'data: {"type":"response.in_progress"}\n\n:'+b' '*2048+b'\n\n');handler.wfile.flush();first_open.set();release_first.wait(5)
                        value=answer(workspace=note('STALE_SOCKET_RESULT'),instruction='不应发布')
                    else:
                        second_seen.set();release_second.wait(5);value=answer(workspace=note('已按新指导重新核实'))
                    handler.wfile.write(b'data: '+json.dumps({'type':'response.completed','response':wire(value)['response']}).encode()+b'\n\n');handler.wfile.flush()
                except (BrokenPipeError,ConnectionResetError):pass
                handler.close_connection=True
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        server_thread=threading.Thread(target=server.serve_forever,daemon=True);server_thread.start()
        self.h.provider=DeepSeekProvider(replace(self.cfg,api_url=f'http://127.0.0.1:{server.server_port}/responses',request_timeout_seconds=5),'offline-test-key')
        actor_snapshot=self.h.snapshot(1);before=deepcopy(self.h.workpad)
        try:
            self.h.start();self.assertTrue(first_open.wait(2))
            self.h.observe_thought('在途到达的新线索',1)
            started=time.monotonic();self.h.message('socket-preempt','请核实任务类别再推进','chat')
            self.assertLess(time.monotonic()-started,1)
            self.assertTrue(second_seen.wait(2),'Cancellation must unblock the old socket without waiting for its deadline')
            self.assertTrue(self.h.current(actor_snapshot));self.assertIsNone(self.h.fatal_error)
            self.assertEqual(self.h.workpad,before)
            self.assertIn('请核实任务类别再推进',json.dumps(requests[1],ensure_ascii=False))
            self.assertIn('在途到达的新线索',json.dumps(requests[1],ensure_ascii=False))
            self.assertIn(note()['question'],json.dumps(requests[1],ensure_ascii=False))
            self.assertNotIn('STALE_SOCKET_RESULT',json.dumps(requests[1]))
            release_second.set();deadline=time.monotonic()+2
            while self.h.workpad['seq']==before['seq'] and time.monotonic()<deadline:time.sleep(.01)
            self.assertEqual(self.h.workpad['note']['question'],'已按新指导重新核实')
            self.assertTrue(any(r['status']=='superseded' for r in self.h.store.rounds()))
        finally:
            self.h.closed.set();self.h._supersede_request('test_cleanup')
            release_first.set();release_second.set();server.shutdown();server.server_close();server_thread.join(2)


if __name__=='__main__':unittest.main()

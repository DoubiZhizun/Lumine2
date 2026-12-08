"""Text-first evidence, one-picture requests and an independent latest-frame OCR queue."""
import base64
from copy import deepcopy
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import socket
import socketserver
from pathlib import Path
import tempfile
import threading
import time
import unittest

from lumine2_client.planner.config import PlannerConfig
from lumine2_client.planner.harness import PlannerHarness
from lumine2_client.planner.ocr import OCRWorker, validate_result
from lumine2_client.planner.protocol import parse_response
from test_stateful_planner import Provider, decision, wire


def body(frame):
    return {'schema_version':1,'frame_id':frame['frame_id'],'width':1280,'height':720,
            'lines':[{'text':'任务类别仍待确认','score':.97,'box':[.02,.2,.25,.3]}]}


def answer(**values):
    return decision(**{'workspace':None,'request_image':False,**values})


class OCRPlannerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.cfg=PlannerConfig(port=0,decision_mode='workspace',actor_mode='adaptive',
            observation_mode='ocr',ocr_url='http://127.0.0.1:9/v1/ocr')
        self.requests=[];self.provider=Provider()
        self.provider.callback=lambda r:(self.requests.append(deepcopy(r)) or wire(answer()))
        self.h=PlannerHarness(self.cfg,Path(self.tmp.name),scope='offline-ocr',goal='推进用户总目标',
            provider=self.provider,actor_session_id='ocr-actor',api_token='offline-only-token-1234567890')
        self.frame()

    def frame(self,obs=0):
        self.h.last_sample=-float('inf')
        self.h.observe(base64.b64encode(b'image').decode(),obs,captured_at=time.time())
        f=self.h.frames[-1]
        self.h.ocr.history.append(validate_result(body(f),f))
        return f

    def tearDown(self):
        self.h.close();self.tmp.cleanup()

    @staticmethod
    def images(request):
        return [c for m in request['input'] for c in m['content'] if c['type']=='input_image']

    def test_default_text_request_and_ocr_provenance(self):
        f=self.h.frames[-1]
        self.provider.callback=lambda r:(self.requests.append(deepcopy(r)) or wire(answer(
            beliefs=[{'id':'task_unknown','text':'任务类别待核对','status':'tentative','evidence':['current']}])) )
        self.h._round();r=self.requests[-1]
        self.assertEqual(self.images(r),[])
        self.assertEqual(r['text']['format']['name'],'game_ocr_v7')
        self.assertEqual(self.h.schema_version,7)
        source=self.h.cognition.value['beliefs'][0]['sources'][0]
        self.assertEqual(source['frame_id'],'ocr:'+f['frame_id'])
        text=' '.join(c.get('text','') for m in r['input'] for c in m['content'])
        self.assertIn('任务类别仍待确认',text)
        self.assertNotIn('data:image',text)
        current=json.loads(r['input'][1]['content'][0]['text'])
        self.assertEqual(current['ocr_observations'][0]['layout']['left'][0][3],'任务类别仍待确认')
        saved=deepcopy(self.h.cognition.value['beliefs'][0]['sources'])
        self.h._round()
        pinned=json.loads(self.requests[-1]['input'][0]['content'][0]['text'])
        self.assertNotIn('sources',pinned['beliefs'][0])
        self.assertEqual(pinned['beliefs'][0]['evidence'],['current'])
        self.assertEqual(self.h.cognition.value['beliefs'][0]['sources'],saved)
        self.assertIsNone(self.h.snapshot(1)['text'])

    def test_requested_picture_is_next_round_only_and_then_text(self):
        values=iter([answer(request_image=True),answer(beliefs=[
            {'id':'visual_check','text':'附图仅用于核实','status':'tentative','evidence':['image:ocr-actor:1']}]),answer()])
        self.provider.callback=lambda r:(self.requests.append(deepcopy(r)) or wire(next(values)))
        self.h._round();self.assertTrue(self.h.request_image)
        latest=self.frame(1);self.h._round();self.assertFalse(self.h.request_image)
        self.h._round()
        self.assertEqual([len(self.images(r)) for r in self.requests],[0,1,0])
        current=json.loads(self.requests[1]['input'][1]['content'][0]['text'])
        self.assertEqual(current['image_manifest'][0]['frame_id'],'image:'+latest['frame_id'])
        self.assertEqual(current['image_manifest'][0]['source_frame_id'],latest['frame_id'])
        self.assertTrue(current['ocr_observations'])
        source=self.h.cognition.value['beliefs'][0]['sources'][0]
        self.assertEqual(source['frame_id'],'image:'+latest['frame_id'])
        self.assertEqual(source['source_frame_id'],latest['frame_id'])

    def test_incomplete_picture_reply_does_not_repeat_images_automatically(self):
        self.h.request_image=True
        response=wire(answer());response['response']['status']='incomplete'
        self.provider.callback=lambda r:response
        with self.assertRaises(ValueError):self.h._round()
        self.assertFalse(self.h.request_image)

    def test_unknown_image_reference_is_rejected_then_corrected_from_feedback(self):
        self.h.request_image=True
        value=answer(beliefs=[{'id':'seen','text':'需继续核对','status':'tentative',
                              'evidence':['image:ocr-actor:999']}])
        self.provider.callback=lambda r:wire(value)
        with self.assertRaises(ValueError) as error:self.h._round()
        self.h.last_model_error=str(error.exception)
        self.assertIn('image:ocr-actor:999',self.h.last_model_error)
        self.assertEqual(self.h.cognition.value['beliefs'],[])
        self.assertFalse(self.h.request_image)
        def corrected(request):
            self.assertEqual(self.images(request),[])
            current=json.loads(request['input'][1]['content'][0]['text'])
            self.assertIn('Use current',current['last_output_error'])
            return wire(answer(beliefs=[{'id':'seen','text':'需继续核对','status':'tentative','evidence':['current']}]))
        self.provider.callback=corrected;self.h._round()
        self.assertEqual(self.h.cognition.value['beliefs'][0]['sources'][0]['frame_id'],'ocr:ocr-actor:0')

    def test_image_request_is_strict_bool_and_goal_invalidates_it(self):
        for value in [None,0,1,'true']:
            with self.assertRaises(ValueError):
                parse_response(wire(answer(request_image=value))['response'],'workspace',observation_mode='ocr')
        self.h.request_image=True
        self.h.message('new-goal','另一个总目标','goal')
        self.assertFalse(self.h.request_image)
        self.assertEqual(replace(self.cfg,decision_mode='stateful',reasoning_effort='low').reasoning_effort,'low')
        with self.assertRaises(ValueError):replace(self.cfg,decision_mode='visual')

    def test_ocr_failure_allows_explicit_picture_request_without_actor_fault(self):
        self.h.ocr.history.clear();self.h.ocr.failed=1
        self.provider.callback=lambda r:wire(answer(request_image=True))
        self.h._round()
        self.assertTrue(self.h.request_image)
        self.assertIsNone(self.h.fatal_error)
        self.assertIsNotNone(self.h.snapshot(1))

    def test_no_unsent_or_stale_screenshot_can_certify_a_text_belief(self):
        self.h.ocr.history.clear();self.h.ocr.failed=1
        self.provider.callback=lambda r:wire(answer(beliefs=[
            {'id':'invented','text':'只在未发送图里看到','status':'observed','evidence':['current']}]))
        with self.assertRaises(ValueError):self.h._round()
        self.assertEqual(self.h.cognition.value['beliefs'],[])
        f=self.h.frames[-1];result=validate_result(body(f),f)
        result['captured_monotonic']=time.monotonic()-100
        self.h.ocr.history.append(result)
        self.assertEqual(self.h.ocr.snapshot()['observations'],[])

    def test_response_identity_confidence_and_boxes_are_checked(self):
        frame=self.h.frames[-1]
        for mutate in [lambda b:b.update(frame_id='different'),
                       lambda b:b['lines'][0].update(score=float('nan')),
                       lambda b:b['lines'][0].update(box=[0,0,2,1])]:
            b=body(frame);mutate(b)
            with self.assertRaises(ValueError):validate_result(b,frame)


class OCRStatefulThinkingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.cfg=PlannerConfig(port=0,decision_mode='stateful',actor_mode='adaptive',
            observation_mode='ocr',ocr_url='http://127.0.0.1:9/v1/ocr',reasoning_effort='low')
        self.requests=[];self.provider=Provider()
        self.provider.callback=lambda r:(self.requests.append(deepcopy(r)) or wire(self.answer()))
        self.h=self.make()

    @staticmethod
    def answer(**values):return decision(**{'request_image':False,**values})

    def make(self):
        h=PlannerHarness(self.cfg,Path(self.tmp.name),scope='offline-native-ocr',goal='推进总目标',
            provider=self.provider,actor_session_id='native-ocr',api_token='offline-only-token-1234567890')
        self.frame(h,0)
        return h

    @staticmethod
    def frame(h,obs):
        h.last_sample=-float('inf');h.observe(base64.b64encode(b'image').decode(),obs,captured_at=time.time())
        f=h.frames[-1];h.ocr.history.append(validate_result(body(f),f))

    def tearDown(self):self.h.close();self.tmp.cleanup()

    def test_old_workpad_and_native_reasoning_are_never_replayed(self):
        self.h.store.save_state('workpad_v1',{'archived_test_marker':'OLD_WORKPAD_NEVER_REPLAY'})
        self.h.close();self.h=self.make()
        def native(request):
            self.requests.append(deepcopy(request));response=wire(self.answer())
            response['response']['usage']['output_tokens_details']['reasoning_tokens']=17
            response['response']['output'].insert(0,{'type':'reasoning','summary':[{'type':'summary_text','text':'PRIVATE_REASONING_NEVER_REPLAY'}]})
            return response
        self.provider.callback=native
        self.h._round();self.h._round()
        for request in self.requests:
            encoded=json.dumps(request)
            self.assertNotIn('OLD_WORKPAD_NEVER_REPLAY',encoded)
            self.assertNotIn('PRIVATE_REASONING_NEVER_REPLAY',encoded)
            self.assertNotIn('workspace',encoded)
            self.assertEqual(request['reasoning'],{'effort':'low'})
            self.assertEqual(request['text']['format']['name'],'game_ocr_v9')
            self.assertEqual(len(request['text']['format']['schema']['required']),7)
        self.assertEqual(self.h.schema_version,9)
        self.assertIsNone(self.h.workpad)
        self.assertIsNone(self.h.snapshot(1)['text'])
        self.assertEqual(self.h.store.state('workpad_v1')['archived_test_marker'],'OLD_WORKPAD_NEVER_REPLAY')

    def test_next_call_image_request_is_consumed_without_workpad(self):
        replies=iter([self.answer(request_image=True),self.answer(),self.answer()])
        self.provider.callback=lambda r:(self.requests.append(deepcopy(r)) or wire(next(replies)))
        self.h._round();self.frame(self.h,1);self.h._round();self.h._round()
        self.assertEqual([len(OCRPlannerTests.images(r)) for r in self.requests],[0,1,0])
        self.assertFalse(self.h.request_image)

    def test_clarification_survives_native_ocr_delivery_without_expanding_legacy_modes(self):
        clarification='这里要求的是冒险等阶，角色等级不能替代；我需要核对冒险等阶是否达到任务门槛，再选择符合条件的任务。'
        self.assertGreater(len(clarification),32)
        self.provider.callback=lambda r:wire(self.answer(instruction=clarification))
        self.h._round()
        self.assertEqual(self.h.snapshot(1)['text'],clarification)
        for mode,observation,value in [('stateful','visual',decision(instruction=clarification)),
                                        ('workspace','ocr',answer(instruction=clarification))]:
            with self.assertRaises(ValueError):
                parse_response(wire(value)['response'],mode,observation_mode=observation)

    def test_clarification_bounds_markers_and_note_validation_remain_strict(self):
        for text in [' '*8,'字'*97,'<think>说明','😀'*97]:
            with self.assertRaises(ValueError):
                parse_response(wire(self.answer(instruction=text))['response'],'stateful',
                               reasoning_effort='low',observation_mode='ocr')
        value=self.answer(instruction='😀'*96)
        self.assertEqual(parse_response(wire(value)['response'],'stateful',
                         reasoning_effort='low',observation_mode='ocr')['instruction'],value['instruction'])
        note={'id':'same','text':'待核实','status':'tentative','evidence':[]}
        with self.assertRaises(ValueError):
            parse_response(wire(self.answer(beliefs=[note,note]))['response'],'stateful',
                           reasoning_effort='low',observation_mode='ocr')

    def test_ocr_continues_during_a_blocked_planner_but_next_call_is_bounded(self):
        entered=threading.Event();release=threading.Event();errors=[]
        def blocked(request):
            self.requests.append(deepcopy(request));entered.set()
            if not release.wait(3):raise TimeoutError('test provider did not release')
            return wire(self.answer())
        self.provider.callback=blocked
        def run():
            try:self.h._round()
            except Exception as exc:errors.append(exc)
        thread=threading.Thread(target=run);thread.start()
        try:
            self.assertTrue(entered.wait(2))
            for obs in range(1,7):self.frame(self.h,obs)
            release.set();thread.join(3);self.assertFalse(thread.is_alive());self.assertEqual(errors,[])
            self.provider.callback=lambda r:(self.requests.append(deepcopy(r)) or wire(self.answer()))
            self.h._round()
            current=json.loads(self.requests[-1]['input'][1]['content'][0]['text'])
            self.assertEqual([v['frame_id'] for v in current['ocr_observations']],['ocr:native-ocr:'+str(i) for i in range(3,7)])
        finally:release.set();thread.join(3)

    def test_user_message_preempts_native_ocr_without_committing_old_reply(self):
        from lumine2_client.planner.provider import PlannerRequestCancelled
        entered=threading.Event();release=threading.Event();errors=[]
        def blocked(request):
            entered.set();release.wait(3);return wire(self.answer(instruction='过时指导不可发布'))
        self.provider.callback=blocked
        def run():
            try:self.h._round()
            except Exception as exc:errors.append(exc)
        thread=threading.Thread(target=run);thread.start()
        try:
            self.assertTrue(entered.wait(2));self.h.message('native-preempt','核实当前任务是否符合总目标','chat')
            release.set();thread.join(3)
            self.assertEqual(len(errors),1);self.assertIsInstance(errors[0],PlannerRequestCancelled)
            self.assertIsNone(self.h.snapshot(1)['text'])
            self.assertEqual(len(self.h.store.pending_messages()),1)
            self.assertEqual(self.h.store.rounds()[0]['status'],'superseded')
        finally:release.set();thread.join(3)

    def test_workspace_field_and_partial_native_reply_are_rejected(self):
        with self.assertRaises(ValueError):
            parse_response(wire(self.answer(workspace=None))['response'],'stateful',reasoning_effort='low',observation_mode='ocr')
        response=wire(self.answer(request_image=True));response['response']['status']='incomplete'
        self.provider.callback=lambda r:response
        with self.assertRaises(ValueError):self.h._round()
        self.assertFalse(self.h.request_image)
        self.assertEqual(self.h.cognition.value['beliefs'],[])


class OCRQueueTests(unittest.TestCase):
    @unittest.skipUnless(hasattr(socket,'AF_UNIX'),'Unix sockets unavailable')
    def test_shared_unix_socket_transport_preserves_response_identity(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_POST(self):
                request=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                raw=json.dumps(body(request)).encode();self.send_response(200)
                self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
        class Server(socketserver.ThreadingMixIn,socketserver.UnixStreamServer):
            daemon_threads=True
        with tempfile.TemporaryDirectory() as root:
            path=str(Path(root)/'ocr.sock');server=Server(path,Handler)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            worker=OCRWorker(PlannerConfig(ocr_socket=path))
            frame={'frame_id':'actor:1','actor_session_id':'actor','observation_index':1,
                   'captured_at':time.time(),'captured_monotonic':time.monotonic(),
                   'data_url':'data:image/jpeg;base64,aQ=='}
            try:
                result=validate_result(worker._infer(frame),frame)
                self.assertEqual(result['frame_id'],'ocr:actor:1')
            finally:
                worker.close();server.shutdown();server.server_close();thread.join(2)

    def test_slow_request_drops_pending_frames_instead_of_blocking_actor(self):
        entered=threading.Event();release=threading.Event();finished=threading.Event();calls=[]
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_POST(self):
                request=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                calls.append(request['frame_id'])
                if len(calls)==1:entered.set();release.wait(2)
                raw=json.dumps(body(request)).encode();self.send_response(200)
                self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
                if len(calls)==2:finished.set()
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        cfg=PlannerConfig(ocr_url=f'http://127.0.0.1:{server.server_port}/v1/ocr')
        worker=OCRWorker(cfg).start()
        def frame(n):return {'frame_id':f'actor:{n}','actor_session_id':'actor','observation_index':n,
            'captured_at':time.time(),'captured_monotonic':time.monotonic(),'data_url':'data:image/jpeg;base64,aQ=='}
        try:
            worker.offer(frame(0));self.assertTrue(entered.wait(2));start=time.monotonic()
            for n in range(1,101):worker.offer(frame(n))
            self.assertLess(time.monotonic()-start,.5)
            release.set();self.assertTrue(finished.wait(3))
            self.assertEqual(calls,['actor:0','actor:100'])
            self.assertGreaterEqual(worker.overwritten,99)
            worker.set_paused(True);worker.offer(frame(101))
            self.assertIsNone(worker.pending)
        finally:
            release.set();worker.close();server.shutdown();server.server_close();thread.join(2)


if __name__=='__main__':unittest.main()

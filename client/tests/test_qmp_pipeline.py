"""Both backends keep the original Windows observation/dispatch barrier."""
import io
import json
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from lumine2_client.run import run_loop


class PipelineTests(unittest.TestCase):
    def run_case(self, backend, *, late=False, capture_error=False):
        events=[]
        infer_started=[threading.Event() for _ in range(3)]
        action_done=[threading.Event() for _ in range(3)]
        action_started=[threading.Event() for _ in range(3)]
        owner=threading.get_ident()
        case=self

        class Game:
            def __init__(self):
                self.stop_event=threading.Event();self.active_keys=set()
                self.action_duration=1/30;self.observations=0
            def _check_stop(self):
                if self.stop_event.is_set():raise KeyboardInterrupt
            def _check_realtime_input(self):self._check_stop()
            def _release_keys(self,keys):self.active_keys.difference_update(keys)
            def _execute_no_op_action(self):self.active_keys.clear()
            def _wait(self,seconds):self.stop_event.wait(seconds)
            def reset(self):pass
            def observe(self):
                index=self.observations;self.observations+=1
                case.assertEqual(threading.get_ident(),owner)
                if index>=2:case.assertTrue(action_done[index-2].is_set())
                events.append(('observe_started',index))
                time.sleep(.01)
                if index:case.assertFalse(action_started[index-1].is_set())
                if capture_error and index==1:raise RuntimeError('test capture failed')
                events.append(('observe_ready',index))
                return object(),{'observation_frame_id':index,'observation_age_ms':0,
                                 'observation_captured_at_unix':time.time()}
            def step(self,action,*,keep_inputs=None,on_slice=None,on_batch_complete=None):
                index=action[0][0][0]
                if index<2:case.assertIn(('observe_ready',index+1),events)
                events.append(('action_started',index));action_started[index].set()
                if index<2:case.assertTrue(infer_started[index+1].wait(1))
                time.sleep(.005)
                action_done[index].set();events.append(('action_done',index))
                if on_slice is not None:
                    for slice_action in action:on_slice(slice_action)
                if on_batch_complete is not None:on_batch_complete()

        def infer(model,frame,instruction,system,index,*args):
            events.append(('infer_started',index));infer_started[index].set()
            if late and index:case.assertTrue(action_done[index-1].wait(1))
            now=time.perf_counter()
            return '',[((index,0,0),[])]*6,{
                'observation_index':index,'inference_status':'completed',
                'inference_finished_monotonic':now,'inference_finished_at_unix':time.time()}

        game=Game();output=io.StringIO()
        args=SimpleNamespace(backend=backend,record_frames=False,instruction='test',
                             max_steps=3,handoff_release_keys=set())
        with patch('lumine2_client.model.inference.infer_action',side_effect=infer):
            if capture_error:
                with self.assertRaisesRegex(RuntimeError,'test capture failed'):
                    run_loop(game,SimpleNamespace(reset=lambda:None),args,output,system_prompt='test')
                self.assertFalse(any(e.is_set() for e in action_started))
            else:
                run_loop(game,SimpleNamespace(reset=lambda:None),args,output,system_prompt='test')
                rows=[json.loads(s) for s in output.getvalue().splitlines()]
                self.assertEqual([r['observation_index'] for r in rows],[0,1,2])
                self.assertEqual([r['action_status'] for r in rows],['executed']*3)

    def test_early_reply_keeps_capture_before_dispatch_for_both_backends(self):
        for backend in ('qmp','windows'):
            with self.subTest(backend=backend):self.run_case(backend)

    def test_late_reply_keeps_the_same_barrier_without_replaying_actions(self):
        for backend in ('qmp','windows'):
            with self.subTest(backend=backend):self.run_case(backend,late=True)

    def test_capture_failure_cannot_start_the_queued_action(self):
        for backend in ('qmp','windows'):
            with self.subTest(backend=backend):self.run_case(backend,capture_error=True)


if __name__=='__main__':unittest.main()

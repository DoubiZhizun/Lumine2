"""Capture must overlap input; the input clock must not accumulate RPC costs."""
import io
import json
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from lumine2_client.model.action_protocol import empty_action_batch
from lumine2_client.run import run_loop


class PipelineTests(unittest.TestCase):
    def test_next_capture_does_not_block_dispatch_of_the_current_action(self):
        action_started=threading.Event()
        second_capture_started=threading.Event()

        class Game:
            stop_event=threading.Event()
            active_keys=set()
            action_duration=1/30
            observations=0

            def _check_stop(self):
                if self.stop_event.is_set():raise KeyboardInterrupt
            def _check_realtime_input(self):self._check_stop()
            def _release_keys(self,keys):self.active_keys.difference_update(keys)
            def _execute_no_op_action(self):self.active_keys.clear()
            def _wait(self,seconds):self.stop_event.wait(seconds)
            def reset(self):pass
            def observe(self):
                self.observations+=1
                if self.observations==2:
                    second_capture_started.set()
                    if not action_started.wait(1):
                        raise RuntimeError('Capture blocked the action coordinator')
                return object(),{'observation_frame_id':self.observations,
                                 'observation_captured_at_unix':time.time(),
                                 'observation_age_ms':0}
            def step(self,action,*,keep_inputs=None):
                action_started.set()
                if not second_capture_started.wait(1):
                    raise RuntimeError('Next capture was not scheduled alongside input')

        def infer(model,frame,instruction,system,index,*args):
            now=time.perf_counter()
            return '',empty_action_batch(),{
                'observation_index':index,'inference_status':'completed',
                'inference_finished_monotonic':now,
                'inference_finished_at_unix':time.time()}

        args=SimpleNamespace(backend='qmp',record_frames=False,instruction='test',
                             max_steps=2,handoff_release_keys=set())
        model=SimpleNamespace(reset=lambda:None)
        output=io.StringIO()
        with patch('lumine2_client.model.inference.infer_action',side_effect=infer):
            run_loop(Game(),model,args,output,system_prompt='test')
        rows=[json.loads(s) for s in output.getvalue().splitlines()]
        self.assertEqual([r['observation_index'] for r in rows],[0,1])
        self.assertEqual([r['action_status'] for r in rows],['executed','executed'])


if __name__=='__main__':unittest.main()

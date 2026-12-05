"""Linux isolation, protocol semantics and fail-safe input regression tests."""
import io
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lumine2_client.env.game_env import GeneralGameEnv
from lumine2_client.env.qmp import QMP
from lumine2_client.env.qmp_env import QMPInput, KEYS, QMPGameEnv
from lumine2_client.env.stop_hotkey import StopController
from lumine2_client.model.action_protocol import FORMAT_MAPPING, parse_output
from lumine2_client.step_log import StepLogger


class FakeQMP:
    def __init__(self): self.events = []
    def call(self, command, args=None):
        self.events.extend((args or {}).get('events', []))
        return {}


class BackendTests(unittest.TestCase):
    def test_linux_real_entry_import_has_no_windows_dependency(self):
        subprocess.run([sys.executable, '-m', 'lumine2_client', '--help'],
                       cwd=ROOT, check=True, capture_output=True)
        self.assertNotIn('lumine2_client.env.windows_input', sys.modules)
        self.assertNotIn('windows_capture', sys.modules)

    def test_all_protocol_keys_have_qemu_codes(self):
        self.assertFalse(set(FORMAT_MAPPING.values()) - {'LMB','MMB','RMB'} - KEYS.keys())

    def test_mouse_signs_wheel_clicks_and_release(self):
        transport = FakeQMP(); inputs = QMPInput(transport)
        inputs.move_mouse(-5, 7); inputs.scroll(-2)
        inputs.set_mouse_button('left', True); inputs.set_mouse_button('left', False)
        self.assertEqual([e['data']['value'] for e in transport.events if e['type']=='rel'], [-5, 7])
        wheel = [e['data'] for e in transport.events if e['type']=='btn' and e['data']['button']=='wheel-down']
        self.assertEqual([e['down'] for e in wheel], [True,False,True,False])
        self.assertEqual(transport.events[-1]['data'], {'down':False,'button':'left'})

    def test_reconnect_releases_recorded_keys_without_unrelated_hotkeys(self):
        with tempfile.TemporaryDirectory() as directory:
            state=Path(directory)/'held.json'
            first=QMPInput(FakeQMP(),state)
            first.set_key('w',True);first.set_mouse_button('left',True)
            transport=FakeQMP();second=QMPInput(transport,state);second.release_all()
            self.assertEqual(json.loads(state.read_text()),[])
            self.assertEqual(len(transport.events),2)
            self.assertFalse(any(e['type']=='key' and e['data']['key']['data']=='print' for e in transport.events))

    def make_env(self):
        env = GeneralGameEnv.__new__(GeneralGameEnv)
        env.inputs = QMPInput(FakeQMP())
        env.active_keys=set(); env.stop_event=threading.Event(); env.running=True
        env._executing_realtime=False; env._focus_wait_seconds=0; env.game_hwnd=None
        env.action_duration=1/30; env._action_timer=None
        return env

    def test_six_slices_single_scheduler_holds_and_releases(self):
        env=self.make_env()
        _,batch=parse_output('<|action_start|>6 -6 1'+ '<|action_sep|>W LB'*6 + '<|action_end|>')
        started=time.monotonic(); env.step(batch)
        elapsed=time.monotonic()-started
        self.assertGreaterEqual(elapsed, .19);self.assertLess(elapsed, .8)
        events=env.inputs.qmp.events
        w=[e['data']['down'] for e in events if e['type']=='key']
        self.assertEqual(w,[True,False])
        self.assertFalse(env.active_keys)
        env._action_timer.close()

    def test_stop_and_error_release_inputs(self):
        for failure in ('stop','exception'):
            env=self.make_env()
            env.active_keys={'w','LMB'}
            with patch.object(env, '_execute_one_step', side_effect=KeyboardInterrupt if failure=='stop' else RuntimeError('test')):
                with self.assertRaises(BaseException): env.step([((0,0,0),['w'])])
            self.assertFalse(env.active_keys)
            self.assertTrue(all(e['data']['down'] is False for e in env.inputs.qmp.events))

    def test_missing_readiness_refuses_before_connect(self):
        with patch('lumine2_client.env.qmp_env.QMP') as transport:
            with self.assertRaises(ValueError):
                QMPGameEnv(qmp_socket='/missing', frame_dir='/missing', target_ready=False)
            transport.assert_not_called()

    def test_stop_signals_cancel_blocked_http_and_restore_handlers(self):
        for signum in (signal.SIGINT, signal.SIGTERM):
            previous=signal.getsignal(signum)
            with StopController() as stop:
                timer=threading.Timer(.05,lambda:os.kill(os.getpid(),signum));timer.start()
                started=time.monotonic()
                with self.assertRaises(KeyboardInterrupt): stop.call(time.sleep,2)
                self.assertLess(time.monotonic()-started,.5)
                timer.join()
            self.assertEqual(signal.getsignal(signum),previous)

    def test_paused_vm_and_stale_capture_refuse_input(self):
        env=QMPGameEnv.__new__(QMPGameEnv)
        env.stop_event=threading.Event();env.running=True;env.capture_error=None
        env.frame_captured_monotonic=time.monotonic();env.max_frame_age_seconds=2;env.action_duration=1/30
        env.qmp=Mock();env.qmp.call.return_value={'running':False}
        with self.assertRaisesRegex(RuntimeError,'paused'):env._assert_game_focus()
        env.qmp.call.return_value={'running':True};env.frame_captured_monotonic-=3
        with self.assertRaisesRegex(RuntimeError,'fresh'):env._assert_game_focus()

    def test_logging_does_not_keep_nested_frames_without_opt_in(self):
        out=io.StringIO(); logger=StepLogger(out,record_frames=False,console_enabled=False)
        logger.submit({'processed_frame':'sensitive','reasoning_history':[{'processed_frame':'sensitive'}]},0,0)
        logger.close();self.assertNotIn('sensitive',out.getvalue())

    def test_qmp_events_are_skipped_and_parallel_calls_serialized(self):
        with tempfile.TemporaryDirectory() as work:
            path=Path(work)/'qmp.sock'; ready=threading.Event(); errors=[]
            def server():
                try:
                    with socket.socket(socket.AF_UNIX) as listener:
                        listener.bind(str(path));listener.listen();ready.set()
                        conn,_=listener.accept()
                        with conn,conn.makefile('rwb') as stream:
                            stream.write(b'{"QMP":{}}\n');stream.flush()
                            for _ in range(3):
                                req=json.loads(stream.readline())
                                stream.write(b'{"event":"TEST"}\n')
                                stream.write((json.dumps({'return':req['execute'],'id':req['id']})+'\n').encode());stream.flush()
                except BaseException as exc:errors.append(exc)
            worker=threading.Thread(target=server);worker.start();ready.wait(2)
            qmp=QMP(path);replies=[]
            calls=[threading.Thread(target=lambda:replies.append(qmp.call('query-status'))) for _ in range(2)]
            for call in calls:call.start()
            for call in calls:call.join(3)
            qmp.close();worker.join(3)
            self.assertEqual(replies,['query-status']*2);self.assertFalse(errors)


if __name__=='__main__': unittest.main()

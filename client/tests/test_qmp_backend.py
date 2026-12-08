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

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lumine2_client.env.game_env import GeneralGameEnv
from lumine2_client.env.qmp import QMP
from lumine2_client.env.qmp_env import QMPInput, QMPRelativePointer, KEYS, QMPGameEnv
from lumine2_client.env.stop_hotkey import StopController
from lumine2_client.model.action_protocol import FORMAT_MAPPING, parse_output
from lumine2_client.step_log import StepLogger


class FakeQMP:
    def __init__(self): self.events = []
    def call(self, command, args=None):
        self.events.extend((args or {}).get('events', []))
        return {}


class BackendTests(unittest.TestCase):
    def pointer_transport(self, absolute=True):
        transport=Mock()
        transport.current=3 if absolute else 2
        transport.cursor=[100,100]
        def call(command,args=None):
            if command=='query-mice':
                return [{'index':i,'name':name,'absolute':is_abs,'current':transport.current==i}
                        for i,name,is_abs in [(2,'PS/2',False),(3,'Tablet',True)]]
            if command=='human-monitor-command':
                transport.current=int(args['command-line'].split()[1]);return ''
            if command=='input-send-event':
                for event in args['events']:
                    data=event['data']
                    if event['type']=='rel':transport.cursor[['x','y'].index(data['axis'])]+=data['value']
                    elif event['type']=='btn' and transport.current==3:transport.cursor[:]=[100,100]
                return {}
            raise AssertionError(command)
        transport.call.side_effect=call
        return transport

    def test_relative_move_then_click_stays_at_the_moved_position(self):
        with tempfile.TemporaryDirectory() as directory:
            transport=self.pointer_transport();inputs=QMPInput(transport)
            inputs.move_mouse(140,-60);inputs.set_mouse_button('left',True);inputs.set_mouse_button('left',False)
            self.assertEqual(transport.cursor,[100,100])  # Original mixed-device failure.
            route=QMPRelativePointer(transport,Path(directory)/'pointer.json');route.acquire()
            inputs.move_mouse(140,-60);inputs.set_mouse_button('left',True);inputs.set_mouse_button('left',False)
            self.assertEqual(transport.cursor,[240,40])
            route.restore();self.assertEqual(transport.current,3)
            self.assertFalse(route.path.exists())

    def test_pointer_recovery_after_owner_dies_preserves_original_tablet(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'pointer.json';transport=self.pointer_transport()
            QMPRelativePointer(transport,path).acquire()  # Simulate SIGKILL without restore.
            self.assertEqual(transport.current,2)
            recovery=QMPRelativePointer(transport,path);recovery.acquire();recovery.restore()
            self.assertEqual(transport.current,3);self.assertFalse(path.exists())

    def test_existing_relative_pointer_is_retained_on_close(self):
        with tempfile.TemporaryDirectory() as directory:
            transport=self.pointer_transport(absolute=False)
            route=QMPRelativePointer(transport,Path(directory)/'pointer.json');route.acquire();route.restore()
            self.assertEqual(transport.current,2)
            self.assertFalse(any(c.args[0]=='human-monitor-command' for c in transport.call.call_args_list))

    def test_missing_relative_device_refuses_before_injecting(self):
        with tempfile.TemporaryDirectory() as directory:
            transport=Mock();transport.call.return_value=[{'index':3,'name':'Tablet','absolute':True,'current':True}]
            route=QMPRelativePointer(transport,Path(directory)/'pointer.json')
            with self.assertRaisesRegex(RuntimeError,'relative mouse'):route.acquire()
            self.assertFalse(route.path.exists())

    def test_pointer_restore_preserves_an_external_mode_change(self):
        with tempfile.TemporaryDirectory() as directory:
            transport=self.pointer_transport();route=QMPRelativePointer(transport,Path(directory)/'pointer.json')
            route.acquire();transport.current=3;route.restore()
            self.assertEqual(transport.current,3);self.assertFalse(route.path.exists())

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
            with StopController(desktop_hotkey=False) as stop:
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

    def capture_env(self):
        env=QMPGameEnv.__new__(QMPGameEnv)
        env.stop_event=threading.Event();env.running=True
        env.capture_error=None;env.capture_closed=threading.Event()
        env.frame_lock=threading.Lock();env.frame_num=1
        env.frame_buffer=np.zeros((1080,1920,3),dtype=np.uint8)
        env.frame_captured_monotonic=time.monotonic()-10
        env.frame_captured_at_unix=time.time()-10
        env.max_frame_age_seconds=2;env.action_duration=1/30
        env._guest_frame='/frames/test.ppm';env._local_frame=Path('/frames/test.ppm')
        env.qmp=Mock();env.qmp.call.return_value={'running':True}
        return env

    def test_observe_reads_latest_completed_capture_without_new_screendump(self):
        env=self.capture_env()
        def transport(command,args=None):
            if command=='screendump':time.sleep(.02)
            return {'running':True}
        env.qmp.call.side_effect=transport
        frames=[np.full((1080,1920,3),n,dtype=np.uint8) for n in (21,42)]
        with patch.object(Path, 'read_bytes', return_value=b'native-ppm'), \
                patch('lumine2_client.env.qmp_env.cv2.imdecode',side_effect=frames):
            env._capture_frame();first,one=env.observe()
            env._capture_frame();second,two=env.observe()
        self.assertEqual(sum(c.args[0]=='screendump' for c in env.qmp.call.call_args_list),2)
        self.assertEqual((int(first[0,0,0]),int(second[0,0,0])),(21,42))
        self.assertGreater(two['observation_frame_id'],one['observation_frame_id'])
        self.assertGreaterEqual(two['observation_age_ms'],20)
        self.assertGreaterEqual(two['observation_capture_duration_ms'],20)
        self.assertLess(two['observation_age_ms'],env.max_frame_age_seconds*1000)

    def test_capture_reuses_exact_native_ppm_bytes(self):
        import tempfile
        for width,height in ((1920,1080),(2560,1440)):
            with self.subTest(size=(width,height)):
                env=self.capture_env()
                raw=f'P6\n{width} {height}\n255\n'.encode()+b'\x01\x02\x03'*(width*height)
                with tempfile.TemporaryDirectory() as directory:
                    env._local_frame=Path(directory)/'capture.ppm'
                    env._local_frame.write_bytes(raw)
                    env._capture_frame()
                    frame,metadata=env.observe()
                self.assertEqual(frame.shape,(height,width,3))
                self.assertEqual(frame[0,0].tolist(),[3,2,1])
                self.assertEqual(env.native_screenshot(),raw)
                self.assertGreater(metadata['capture_id'],0)

    def test_resolution_change_during_capture_refuses_cached_observations_and_inputs(self):
        env=self.capture_env()
        frames=[np.zeros(shape,dtype=np.uint8) for shape in ((1080,1920,3),(1440,2560,3))]
        with patch.object(Path,'read_bytes',return_value=b'native-ppm'), \
                patch('lumine2_client.env.qmp_env.cv2.imdecode',side_effect=frames):
            env._capture_frame()
            with self.assertRaisesRegex(RuntimeError,'changed resolution'):env._capture_frame()
        self.assertEqual(env.frame_num,2)
        with self.assertRaisesRegex(RuntimeError,'Capture failed'):env.observe()
        with self.assertRaisesRegex(RuntimeError,'Capture failed'):env._assert_game_focus()

    def test_capture_failure_cannot_fall_back_to_cached_frame(self):
        env=self.capture_env()
        with patch.object(Path, 'read_bytes', return_value=b'native-ppm'), \
                patch('lumine2_client.env.qmp_env.cv2.imdecode',return_value=None):
            with self.assertRaisesRegex(RuntimeError,'1920x1080'):env._capture_frame()
        with self.assertRaisesRegex(RuntimeError,'Capture failed'):env.observe()
        self.assertTrue(env.capture_closed.is_set())
        self.assertEqual(env.frame_num,1)
        with self.assertRaisesRegex(RuntimeError,'Capture failed'):env._assert_game_focus()

    def test_stop_during_capture_does_not_publish_a_frame(self):
        env=self.capture_env()
        def transport(command,args=None):env.stop_event.set();return {}
        env.qmp.call.side_effect=transport
        with patch.object(Path, 'read_bytes', return_value=b'native-ppm'), \
                patch('lumine2_client.env.qmp_env.cv2.imdecode',return_value=env.frame_buffer):
            with self.assertRaises(KeyboardInterrupt):env._capture_frame()
        self.assertEqual(env.frame_num,1)

    def test_background_publish_cannot_change_the_selected_native_screenshot(self):
        env=self.capture_env()
        frames=[np.full((1080,1920,3),n,dtype=np.uint8) for n in (21,42)]
        with patch.object(Path,'read_bytes',side_effect=[b'first-ppm',b'second-ppm']), \
                patch('lumine2_client.env.qmp_env.cv2.imdecode',side_effect=frames):
            env._capture_frame();first,one=env.observe()
            env._capture_frame()
            self.assertEqual(env.native_screenshot(),b'first-ppm')
            second,two=env.observe()
        self.assertEqual((int(first[0,0,0]),int(second[0,0,0])),(21,42))
        self.assertEqual(env.native_screenshot(),b'second-ppm')
        self.assertNotEqual(one['capture_id'],two['capture_id'])

    def test_background_capture_failure_refuses_cached_observations_and_inputs(self):
        env=self.capture_env();env._capture_stop=threading.Event()
        env._capture_frame=Mock(side_effect=RuntimeError('test capture worker failed'))
        env._capture_thread=threading.Thread(target=env._capture_loop)
        env._capture_thread.start();env._capture_thread.join(1)
        self.assertFalse(env._capture_thread.is_alive())
        self.assertTrue(env.capture_closed.is_set())
        with self.assertRaisesRegex(RuntimeError,'Capture failed'):env.observe()
        with self.assertRaisesRegex(RuntimeError,'Capture failed'):env._assert_game_focus()

    def test_capture_worker_stop_interrupts_its_idle_wait_and_joins(self):
        env=self.capture_env();env._capture_stop=threading.Event();env.qmp.timeout=.1
        captured=threading.Event()
        env._capture_frame=Mock(side_effect=captured.set)
        env._capture_thread=threading.Thread(target=env._capture_loop)
        env._capture_thread.start()
        self.assertTrue(captured.wait(1))
        env._stop_capture()
        self.assertFalse(env._capture_thread.is_alive())

    def clock_env(self,clock,*,initial_check=0,wakeup_lateness=0):
        env=QMPGameEnv.__new__(QMPGameEnv)
        env.__dict__.update(self.make_env().__dict__)
        checks=[]
        def check():
            if not checks:clock[0]+=initial_check
            checks.append(clock[0]);return False
        env._assert_game_focus=check
        class Timer:
            def wait(self,seconds,stop):clock[0]+=seconds+wakeup_lateness;return False
        env._action_timer=Timer()
        return env

    def test_initial_check_does_not_shorten_first_slice(self):
        clock=[0.0];env=self.clock_env(clock,initial_check=.012);events=[]
        env.inputs.move_mouse=lambda dx,dy:events.append(clock[0]) or True
        with patch('time.monotonic',side_effect=lambda:clock[0]):
            env.step([((1,0,0),[])]*6)
        self.assertAlmostEqual(events[0],.012)
        for a,b in zip(events,events[1:]):self.assertAlmostEqual(b-a,1/30)
        self.assertAlmostEqual(clock[0],.212)

    def test_late_wakeups_do_not_compress_later_slices(self):
        clock=[0.0];env=self.clock_env(clock,wakeup_lateness=.001);events=[]
        env.inputs.move_mouse=lambda dx,dy:events.append(clock[0]) or True
        with patch('time.monotonic',side_effect=lambda:clock[0]):
            env.step([((1,0,0),[])]*6)
        for a,b in zip(events,events[1:]):self.assertAlmostEqual(b-a,1/30+.001)
        self.assertAlmostEqual(clock[0],.206)

    def test_overrun_slice_does_not_receive_an_extra_full_interval(self):
        clock=[0.0];env=self.clock_env(clock);events=[]
        def move(dx,dy):
            events.append(clock[0])
            if len(events)==1:clock[0]+=.040
            return True
        env.inputs.move_mouse=move
        with patch('time.monotonic',side_effect=lambda:clock[0]):
            env.step([((1,0,0),[])]*6)
        self.assertEqual(len(events),6)
        self.assertAlmostEqual(events[1],.040)
        for a,b in zip(events[1:],events[2:]):self.assertAlmostEqual(b-a,1/30)
        self.assertAlmostEqual(clock[0],.040+5/30)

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

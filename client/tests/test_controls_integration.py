"""Exercise the real native/QMP schedulers with a virtual clock and input peers.

No desktop, VM, kernel input device or model service is accessed.
"""
from concurrent.futures import Future
from functools import partial
import signal
from threading import Event, Lock, get_ident
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from lumine2_client.env import game_env
from lumine2_client.env.action_continuity import ActionContinuity, ContinuitySettings, action_profile
from lumine2_client.env.qmp_env import QMPGameEnv, QMPInput
from lumine2_client.env.stop_hotkey import StopController
from lumine2_client.planner.protocol import PlanUnavailable
from lumine2_client.run import _execute_batch


MOVING = [((0, 0, 0), ['w'])] * 6


class ControlsIntegrationTests(unittest.TestCase):
    def scenario(self, backend, *, adaptive=True, ready_at=.28, fault=None):
        now = [100.0]
        events, threads = [], set()
        env_class = QMPGameEnv if backend == 'qmp' else game_env.GeneralGameEnv
        env = env_class.__new__(env_class)
        env.stop_event, env.capture_closed = Event(), Event()
        env.running, env.active_keys = True, set()
        env._executing_realtime, env._focus_wait_seconds = False, 0.0
        env._action_timer, env.game_hwnd = None, 7
        env.action_duration, env.max_frame_age_seconds = 1 / 30, 2
        env.frame_lock, env.frame_num, env.capture_error = Lock(), 0, None
        env._frame_name, env._closed_qmp = 'test-target', False
        env._status_checked_at, env._status_running = now[0], True
        desktop = SimpleNamespace(foreground_window=lambda: 7, window_exists=lambda _: True)

        def key(name, pressed):
            threads.add(get_ident())
            events.append((name, pressed))
            return True

        def call(command, arguments=None):
            if command == 'query-status':
                return {'running': True}
            self.assertEqual(command, 'input-send-event')
            for event in arguments['events']:
                self.assertEqual(event['type'], 'key')
                key(event['data']['key']['data'], event['data']['down'])
            return {}

        env.qmp = SimpleNamespace(call=call)
        env.inputs = QMPInput(env.qmp) if backend == 'qmp' else SimpleNamespace(set_key=key)

        def publish():
            env.frame_num += 1
            env.frame_captured_monotonic = now[0]
            level = 50 + round((now[0] - 100) * 80)
            env.frame_buffer = np.full((12, 20, 3), level, np.uint8)

        def advance(seconds):
            now[0] += max(0, seconds)
            publish()

        publish()
        env._wait = advance
        reply, timing = Future(), {}
        adapter = ActionContinuity(ContinuitySettings('adaptive', 180), action_profile({'W': 'continuous'}))

        def wait_for_reply(_, *, timeout):
            advance(timeout)
            if fault == 'stop':
                env.stop_event.set()
            elif fault == 'capture':
                env.capture_error = RuntimeError('capture disconnected')
            elif fault == 'focus':
                desktop.foreground_window = lambda: 9
            elif fault == 'stale':
                env.frame_captured_monotonic = now[0] - 1
            elif fault == 'reply':
                reply.set_exception(ConnectionError('model disconnected'))
            if ready_at is not None and now[0] >= 100 + ready_at and not reply.done():
                reply.set_result(('', MOVING, {}))

        def guard():
            if fault == 'pause' and now[0] >= 100.24:
                raise PlanUnavailable('operator paused')

        handoff = partial(adapter.handoff, clock=lambda: now[0], wait_for_reply=wait_for_reply)
        with (patch.object(game_env, 'desktop', desktop),
              patch('lumine2_client.run.time.monotonic', lambda: now[0]),
              patch('lumine2_client.run.time.perf_counter', lambda: now[0]),
              patch('lumine2_client.run.wait', wait_for_reply),
              patch.object(adapter, 'handoff', handoff)):
            try:
                _execute_batch(env, MOVING, timing, {'w'}, reply, guard,
                               continuity=adapter if adaptive else None,
                               next_requested_at=100, predicted_latency=1.0)
            except KeyboardInterrupt:
                if fault != 'stop':
                    raise
        return env, timing, events, threads

    def test_default_six_slices_are_unchanged_on_both_input_paths(self):
        for backend in ('windows', 'qmp'):
            with self.subTest(backend=backend):
                env, timing, events, threads = self.scenario(backend, adaptive=False)
                self.assertAlmostEqual(timing['action_slices_duration_ms'], 200)
                self.assertAlmostEqual(timing['action_finished_monotonic'], 100.2)
                self.assertEqual(events, [('w', True), ('w', False)])
                self.assertEqual(env.active_keys, set())
                self.assertEqual(threads, {get_ident()})

    def test_delayed_successor_continues_without_replaying_the_six_slices(self):
        for backend in ('windows', 'qmp'):
            with self.subTest(backend=backend):
                env, timing, events, threads = self.scenario(backend)
                self.assertEqual(env.active_keys, {'w'})
                self.assertEqual(events, [('w', True)])
                self.assertEqual(threads, {get_ident()})
                self.assertAlmostEqual(timing['action_slices_duration_ms'], 200)
                trace = timing['action_continuity']
                self.assertEqual(trace['executed_frames'], MOVING)
                self.assertEqual(trace['reason'], 'successor')
                self.assertGreater(trace['extension']['duration_ms'], 0)
                self.assertLessEqual(trace['extension']['duration_ms'], 180.001)

    def test_absent_successor_releases_at_the_180ms_budget_on_both_paths(self):
        for backend in ('windows', 'qmp'):
            with self.subTest(backend=backend):
                env, timing, events, _ = self.scenario(backend, ready_at=None)
                self.assertFalse(env.active_keys)
                self.assertEqual(events, [('w', True), ('w', False)])
                self.assertAlmostEqual(timing['action_continuity']['extension']['duration_ms'], 180)
                self.assertAlmostEqual(timing['action_finished_monotonic'], 100.38)

    def test_pause_capture_stale_frame_and_peer_failure_release_on_both_paths(self):
        for backend in ('windows', 'qmp'):
            for fault in ('pause', 'capture', 'stale', 'reply', 'stop'):
                with self.subTest(backend=backend, fault=fault):
                    env, timing, events, _ = self.scenario(backend, fault=fault)
                    self.assertFalse(env.active_keys)
                    self.assertEqual(events, [('w', True), ('w', False)])
                    self.assertLessEqual(timing['action_finished_monotonic'], 100.38)
                    if fault == 'pause':
                        self.assertTrue(timing['control_interrupted'])
                        self.assertEqual(timing['action_continuity']['reason'], 'control_interrupted')

    def test_native_focus_loss_does_not_refocus_or_wait_during_handoff(self):
        env, timing, events, _ = self.scenario('windows', fault='focus')
        self.assertFalse(env.active_keys)
        self.assertEqual(events, [('w', True), ('w', False)])
        self.assertEqual(timing['action_continuity']['reason'], 'focus_changed')
        self.assertLess(timing['action_finished_monotonic'], 100.25)

    def test_qmp_handoff_checks_do_not_make_blocking_status_calls(self):
        env = QMPGameEnv.__new__(QMPGameEnv)
        env._closed_qmp, env._frame_name = False, 'target'
        env.stop_event, env.capture_error = Event(), None
        env._status_checked_at, env._status_running, env.action_duration = 10.0, True, 1 / 30
        def forbidden(*_):
            self.fail('handoff must not issue a synchronous QMP status call')
        env.qmp = SimpleNamespace(call=forbidden)
        with patch('lumine2_client.env.qmp_env.time.monotonic', return_value=10.05):
            self.assertEqual(env.continuity_focus(), ('qmp', 'target'))
            env._status_running = False
            self.assertIsNone(env.continuity_focus())
            env._status_running, env._status_checked_at = True, 9.0
            self.assertIsNone(env.continuity_focus())

    def test_qmp_base_initialization_and_cleanup_never_touch_host_input(self):
        env = QMPGameEnv.__new__(QMPGameEnv)
        env.inputs = SimpleNamespace(set_key=lambda *_: True)
        env._init_capture = lambda: None
        with patch.object(game_env, 'desktop') as desktop:
            game_env.GeneralGameEnv.__init__(env, crop_to_window=False)
            game_env.GeneralGameEnv.close(env)
        desktop.open_input.assert_not_called()
        desktop.close_input.assert_not_called()
        desktop.close_display.assert_not_called()

    def test_native_hotkey_startup_failure_restores_signal_handlers(self):
        original = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}
        with patch('lumine2_client.env.stop_hotkey.platform_modules', side_effect=RuntimeError('desktop unavailable')):
            with self.assertRaisesRegex(RuntimeError, 'desktop unavailable'):
                with StopController():
                    self.fail('startup should have failed')
        self.assertEqual(original, {s: signal.getsignal(s) for s in original})

    def test_native_window_crop_keeps_monitor_offset_while_qmp_keeps_full_frame(self):
        env = game_env.GeneralGameEnv.__new__(game_env.GeneralGameEnv)
        env.crop_to_window, env.game_hwnd = True, 7
        env._monitor_rect, env._last_crop_size = (-100, 0, 400, 300), None
        gui = SimpleNamespace(IsWindow=lambda _: True, IsIconic=lambda _: False,
                              GetClientRect=lambda _: (0, 0, 200, 100),
                              ClientToScreen=lambda *_: (-50, 20))
        api = SimpleNamespace(MonitorFromWindow=lambda *_: 1,
                              GetMonitorInfo=lambda _: {'Monitor': env._monitor_rect})
        frame = np.arange(300 * 500 * 3, dtype=np.uint8).reshape(300, 500, 3)
        with (patch('lumine2_client.env.game_env.sys.platform', 'win32'),
              patch.dict('sys.modules', {'win32gui': gui, 'win32api': api})):
            crop = env._crop_frame_to_window(frame)
            qmp = QMPGameEnv.__new__(QMPGameEnv)
            self.assertIs(qmp._crop_frame_to_window(frame), frame)
        np.testing.assert_array_equal(crop, frame[20:120, 50:250])


if __name__ == '__main__':
    unittest.main()

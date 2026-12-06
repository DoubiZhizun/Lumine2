"""Incident evidence and count retention, including slow/stopped sessions."""
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock

import numpy as np

from lumine2_client.runtime_log import RuntimeLog, exception_details
from lumine2_client.model.inference import cancelled_record
from lumine2_client.run import run_loop
from lumine2_client import cli


class RecorderTests(unittest.TestCase):
    def rows(self, root, table):
        with sqlite3.connect(Path(root) / 'recorder.sqlite3') as db:
            return [json.loads(r[0]) for r in db.execute(f'SELECT payload FROM {table} ORDER BY id')]

    def test_count_retention_survives_restart_and_does_not_expire_old_actions_or_images(self):
        with tempfile.TemporaryDirectory() as root:
            image = np.zeros((40, 60, 3), dtype=np.uint8)
            with RuntimeLog(root, action_limit=3, frame_limit=3, step_limit=3) as log:
                first_session = log.session_id
                for index in range(7):
                    log.action(observation_index=index)
                    log.step(dict(timestamp=time.time(), observation_index=index))
                    log.frame(image, observation_index=index)
            self.assertEqual([r['observation_index'] for r in self.rows(root, 'actions')], [4, 5, 6])
            self.assertEqual([r['observation_index'] for r in self.rows(root, 'steps')], [4, 5, 6])
            with sqlite3.connect(Path(root) / 'recorder.sqlite3') as db:
                for table in ('frames', 'actions', 'steps', 'events'):
                    db.execute(f'UPDATE {table} SET timestamp=1')
            # Low frequency and a multi-day pause do NOT expire count history.
            with RuntimeLog(root, action_limit=3, frame_limit=3, step_limit=3):
                pass
            self.assertEqual(len(self.rows(root, 'actions')), 3)
            self.assertEqual(len(self.rows(root, 'steps')), 3)
            self.assertEqual(len(list((Path(root) / 'screenshots').glob('*.jpg'))), 3)
            self.assertFalse(any(r['session_id'] == first_session for r in self.rows(root, 'events')))
            with RuntimeLog(root, action_limit=3, frame_limit=3, step_limit=3) as log:
                log.action(observation_index=7)
                log.frame(image, observation_index=7)
            self.assertEqual([r['observation_index'] for r in self.rows(root, 'actions')], [5, 6, 7])
            self.assertEqual(len(list((Path(root) / 'screenshots').glob('*.jpg'))), 3)

    def test_size_guard_and_crash_orphan_cleanup(self):
        with tempfile.TemporaryDirectory() as root:
            with RuntimeLog(root, frame_bytes=1500) as log:
                for index in range(4):
                    log.frame(np.zeros((40, 60, 3), dtype=np.uint8), observation_index=index)
            self.assertLessEqual(sum(f.stat().st_size for f in (Path(root) / 'screenshots').glob('*.jpg')), 1500)
            self.assertTrue(any(r['event'] == 'storage_budget_pruned' for r in self.rows(root, 'events')))
            orphan = Path(root) / 'screenshots' / 'orphan.jpg.tmp'
            orphan.write_bytes(b'incomplete')
            with RuntimeLog(root):
                pass
            self.assertFalse(orphan.exists())

    def test_failure_preserves_breadcrumbs_and_stack_without_locals_or_urls(self):
        with tempfile.TemporaryDirectory() as root:
            try:
                with RuntimeLog(root) as log:
                    log.emit('capture_started', capture_id=12)
                    raise ValueError('failed https://user:private@example.test/path?token=private token=private')
            except ValueError:
                pass
            rows = self.rows(root, 'events')
            self.assertEqual(rows[-1]['event'], 'session_finished')
            self.assertEqual(rows[-1]['error'][0]['type'], 'ValueError')
            self.assertNotIn('private', json.dumps(rows))
            self.assertTrue(rows[-1]['error'][0]['stack'])

    def test_storage_error_silently_disables_recording_without_stopping(self):
        with tempfile.TemporaryDirectory() as root:
            log = RuntimeLog(root)
            with patch.object(log, '_insert', side_effect=OSError('disk full')):
                log.emit('test_error')
                limit = time.monotonic() + 2
                while log.error is None and time.monotonic() < limit:
                    time.sleep(.01)
                self.assertIsNotNone(log.error)
                log.check()
                self.assertIsNone(log.frame(np.zeros((1, 1, 3), dtype=np.uint8), observation_index=99))
                log.action(observation_index=99)
            log.close()

    def test_slow_writer_drops_excess_frames_then_recovers(self):
        entered, resume = threading.Event(), threading.Event()
        with tempfile.TemporaryDirectory() as root:
            log = RuntimeLog(root)
            original = log._insert
            def slow(db, table, row):
                entered.set()
                resume.wait(2)
                return original(db, table, row)
            try:
                with patch.object(log, '_insert', side_effect=slow):
                    log.emit('synthetic_slow_write')
                    self.assertTrue(entered.wait(1))
                    paths = [log.frame(None, observation_index=i, native=b'P6\n1 1\n255\n\x01\x02\x03') for i in range(20)]
                    self.assertEqual(sum(p is not None for p in paths), 8)
                    self.assertEqual(log.dropped['frame'], 12)
                    self.assertIsNone(log.error)
                    log.check()
                    resume.set()
                    deadline = time.monotonic()+2
                    while not log.queue.empty() and time.monotonic() < deadline: time.sleep(.01)
            finally:
                resume.set()
                log.close()
            for path in filter(None, paths):
                self.assertEqual((Path(root)/path).read_bytes(), b'P6\n1 1\n255\n\x01\x02\x03')

    def test_unwritable_log_root_and_export_do_not_raise(self):
        from lumine2_client.step_log import best_effort_output, StepLogger
        with tempfile.TemporaryDirectory() as root:
            blocker = Path(root)/'not-a-directory'
            blocker.write_bytes(b'preserve')
            with RuntimeLog(blocker/'flight') as log:
                self.assertIsNotNone(log.error)
                log.emit('test')
                log.check()
            with best_effort_output(blocker/'export.jsonl') as output:
                self.assertIsNone(output)
            sink = Mock()
            sink.write.side_effect = OSError('disk full')
            recorder = Mock()
            writer = StepLogger(sink, recorder=recorder, console_enabled=False)
            try:
                writer.submit({'inference_finished_at_unix': time.time()}, 1, 0)
                writer.submit({'inference_finished_at_unix': time.time()}, 2, 1)
            finally: writer.close()
            self.assertEqual(recorder.step.call_count, 2)
            self.assertEqual(sink.write.call_count, 1)
            writer.check()

    def test_native_ppm_is_saved_without_image_encoding(self):
        raw = b'P6\n2 1\n255\n\x01\x02\x03\x04\x05\x06'
        with tempfile.TemporaryDirectory() as root, patch('cv2.imencode', side_effect=AssertionError('no recompression')):
            with RuntimeLog(root, frame_limit=3) as log:
                path = log.frame(None, observation_index=1, native=raw)
            self.assertTrue(path.endswith('.ppm'))
            self.assertEqual((Path(root)/path).read_bytes(), raw)

    def test_actual_loop_continues_with_disabled_recorder(self):
        class Game:
            def __init__(self):
                self.stop_event = threading.Event()
                self.active_keys = set()
                self.action_duration = 1/30
                self.batches = 0
            def _check_stop(self):
                if self.stop_event.is_set(): raise KeyboardInterrupt
            def _check_realtime_input(self): self._check_stop()
            def _wait(self, seconds): self.stop_event.wait(seconds)
            def _release_keys(self, keys): self.active_keys.difference_update(keys)
            def _execute_no_op_action(self): self.active_keys.clear()
            def reset(self): pass
            def observe(self): return object(), {}
            def step(self, action, **kwargs): self.batches += 1
        def infer(model, frame, instruction, system, index, *args):
            return '', [((0,0,0), [])]*6, {'observation_index': index,
                'inference_finished_monotonic': time.perf_counter(), 'inference_finished_at_unix': time.time()}
        with tempfile.TemporaryDirectory() as root:
            log = RuntimeLog(root)
            log.error = OSError('synthetic unavailable disk')
            game = Game()
            args = SimpleNamespace(backend='qmp', record_frames=False, instruction='test', max_steps=3,
                                   handoff_release_keys=set(), runtime_log=log)
            try:
                with patch('lumine2_client.model.inference.infer_action', side_effect=infer):
                    run_loop(game, SimpleNamespace(reset=lambda:None), args, None, system_prompt='test')
                self.assertEqual(game.batches, 3)
            finally: log.close()

    def test_bad_diagnostic_history_does_not_discard_valid_action(self):
        from lumine2_client.model.inference import infer_action
        model = SimpleNamespace(complete=lambda *a, **kw: 'valid', last_request_timing=None,
                                mode='reasoning', last_reasoning_context={'history': [[
                                    {'role':'user','content':123}, {'role':'assistant','content':'bad-history'}]]})
        def parse(text):
            if text == 'bad-history': raise ValueError('old diagnostic reply is malformed')
            return '', [((0,0,0), [])]*6
        _, action, row = infer_action(model, None, 'test', {'role':'system','content':'test'}, 0, lambda _: None, parse)
        self.assertEqual(len(action), 6)
        self.assertTrue(row['history_recording_failed'])
        self.assertNotIn('error', row)

    def test_startup_failure_is_recorded_before_environment_exists(self):
        with tempfile.TemporaryDirectory() as root:
            client = Mock()
            client.check_server_config.side_effect = ValueError('bad server config')
            client.__enter__ = Mock(return_value=client)
            client.__exit__ = Mock(return_value=False)
            with patch.dict('os.environ', {'LUMINE_LOG_ROOT': root}), \
                    patch('lumine2_client.model.client.make_model_client', return_value=client):
                with self.assertRaisesRegex(ValueError, 'bad server config'):
                    cli.run_evaluation(Mock(), ['--backend', 'qmp', '--target-ready',
                                               '--game', 'genshin_impact_cn', '--start-delay', '0'])
            rows = self.rows(Path(root) / 'flight', 'events')
            self.assertEqual(rows[-1]['event'], 'session_finished')
            self.assertEqual(rows[-1]['outcome'], 'error')

    def test_qmp_lock_timeout_has_distinct_wait_timing_and_pending_owner(self):
        from lumine2_client.env.qmp import QMP
        from collections import deque
        qmp = QMP.__new__(QMP)
        qmp.lock = threading.Lock()
        qmp._state_lock = threading.Lock()
        qmp._pending, qmp._recent = {}, deque(maxlen=128)
        qmp._local = threading.local()
        qmp.timeout, qmp.diagnostics = .02, None
        qmp.lock.acquire()
        try:
            with self.assertRaisesRegex(TimeoutError, 'lock wait'):
                qmp.call('screendump', {'filename': 'never log this'})
        finally:
            qmp.lock.release()
        timing = qmp.last_call_timing
        self.assertEqual(timing['phase'], 'lock_wait')
        self.assertGreaterEqual(timing['lock_wait_ms'], 19)
        self.assertNotIn('rpc_ms', timing)
        self.assertNotIn('never log this', json.dumps(qmp.diagnostic_snapshot()))

    def test_release_failure_inside_real_action_batch_preserves_guard_error(self):
        from lumine2_client.env.game_env import GeneralGameEnv
        game = GeneralGameEnv.__new__(GeneralGameEnv)
        game.diagnostics = Mock()
        game._assert_game_focus = Mock(side_effect=RuntimeError('stale image'))
        game._execute_no_op_action = Mock(side_effect=RuntimeError('release failed'))
        with self.assertRaisesRegex(RuntimeError, 'stale image'):
            game.step([((0, 0, 0), [])])
        self.assertEqual(game.diagnostics.emit.call_args.args[0], 'cleanup_failed')

    def test_real_scheduler_records_six_action_slices_with_their_observation(self):
        from lumine2_client.env.game_env import GeneralGameEnv
        from lumine2_client.run import _execute_batch
        game = GeneralGameEnv.__new__(GeneralGameEnv)
        game.stop_event = threading.Event()
        game.running = True
        game.active_keys = set()
        game.action_duration = 1 / 30
        game._focus_wait_seconds = 0
        game._action_timer = None
        game._assert_game_focus = lambda: False
        game._execute_no_op_action = lambda: None
        with tempfile.TemporaryDirectory() as root:
            with RuntimeLog(root) as log:
                game.diagnostics = log
                _execute_batch(game, [((0, 0, 0), [])] * 6, {'observation_index': 27}, set())
            rows = self.rows(root, 'actions')
            self.assertEqual([r['slice_index'] for r in rows], list(range(6)))
            self.assertEqual({r['observation_index'] for r in rows}, {27})
            self.assertEqual({r['status'] for r in rows}, {'completed'})
        if game._action_timer:
            game._action_timer.close()

    def test_cancelled_record_without_capture_metadata_never_reuses_old_http_timing(self):
        model = SimpleNamespace(last_request_timing={'request_started_at_unix': time.time()})
        row = cancelled_record(model, 3, {}, cancelled=False)
        self.assertNotIn('request_started_at_unix', row)
        self.assertEqual(row['observation_index'], 3)

    def test_capture_error_and_release_error_do_not_hide_the_original_guard_failure(self):
        capture_started, action_failed = threading.Event(), threading.Event()

        class Game:
            stop_event = threading.Event()
            active_keys = set()
            action_duration = 1 / 30
            observations = 0
            def _check_stop(self):
                if self.stop_event.is_set():
                    raise KeyboardInterrupt
            def _wait(self, seconds): self.stop_event.wait(seconds)
            def reset(self): pass
            def observe(self):
                self.observations += 1
                if self.observations == 2:
                    capture_started.set()
                    action_failed.wait(1)
                    raise RuntimeError('screenshot stalled')
                return np.zeros((40, 60, 3), dtype=np.uint8), {'observation_frame_id': 1}
            def step(self, action, **kwargs):
                capture_started.wait(1)
                action_failed.set()
                raise RuntimeError('No fresh virtual-display frame; refusing input')
            def _execute_no_op_action(self):
                raise RuntimeError('release failed too')

        def infer(*args):
            return '', [((0, 0, 0), [])] * 6, dict(observation_index=0,
                    inference_finished_monotonic=time.perf_counter(), inference_finished_at_unix=time.time())

        with tempfile.TemporaryDirectory() as root:
            with RuntimeLog(root) as log:
                args = SimpleNamespace(backend='qmp', record_frames=False, instruction='test',
                                       max_steps=2, handoff_release_keys=set(), runtime_log=log)
                with patch('lumine2_client.model.inference.infer_action', side_effect=infer):
                    with self.assertRaisesRegex(RuntimeError, 'No fresh virtual-display'):
                        run_loop(Game(), SimpleNamespace(reset=lambda: None), args, None, system_prompt='test')
            steps = self.rows(root, 'steps')
            self.assertEqual([r['observation_index'] for r in steps], [0, 1])
            self.assertEqual([r['action_status'] for r in steps], ['interrupted', 'observation_error'])
            self.assertIn('screenshot stalled', steps[-1]['error'])
            self.assertTrue(any(r['event'] == 'cleanup_failed' for r in self.rows(root, 'events')))


if __name__ == '__main__':
    unittest.main()

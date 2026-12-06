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

    def test_storage_error_is_visible_and_stops_before_silent_loss(self):
        with tempfile.TemporaryDirectory() as root:
            log = RuntimeLog(root)
            with patch.object(log, '_insert', side_effect=OSError('disk full')):
                log.emit('test_error')
                limit = time.monotonic() + 2
                while log.error is None and time.monotonic() < limit:
                    time.sleep(.01)
                with self.assertRaisesRegex(RuntimeError, 'recorder failed'):
                    log.check()
            with self.assertRaises(RuntimeError):
                log.close()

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

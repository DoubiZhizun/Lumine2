"""Exact event counts, finite windows and measurement failure behavior."""
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest

PATH = Path(__file__).resolve().parents[1] / 'scripts' / 'throughput_probe.py'
spec = importlib.util.spec_from_file_location('throughput_probe', PATH)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class ThroughputTests(unittest.TestCase):
    def test_completed_slices_are_counted_individually_and_deadline_stops(self):
        with tempfile.TemporaryDirectory() as directory:
            prefix = Path(directory) / 'capture'
            meter = probe.Metrics(prefix, 1)
            stop = threading.Event()
            meter.stop_controller = SimpleNamespace(event=stop)
            meter.begin()
            meter.record('batch_started')
            for _ in range(5):
                meter.record('slice_started')
                meter.record('slice_completed')
            meter.record('slice_started')  # An interrupted sixth slice is not completed.
            self.assertTrue(stop.wait(3))
            meter.record('slice_completed')  # Outside the finite window.
            meter.close()
            seconds = [json.loads(s) for s in Path(str(prefix)+'.seconds.jsonl').read_text().splitlines()]
            self.assertEqual(len(seconds), 1)
            self.assertEqual(seconds[0]['slice_started'], 6)
            self.assertEqual(seconds[0]['slice_completed'], 5)
            self.assertEqual(seconds[0]['batch_completed'], 0)
            self.assertEqual(seconds[0]['request_started'], 0)

    def test_writer_error_does_not_stop_client(self):
        with tempfile.TemporaryDirectory() as directory:
            meter = probe.Metrics(Path(directory)/'capture', 1)
            stop = threading.Event()
            meter.stop_controller = SimpleNamespace(event=stop)
            meter.error = OSError('synthetic output failure')
            meter.record('qmp_messages')  # Never throw after an acknowledged key-up.
            self.assertFalse(stop.is_set())
            meter.close()

    def test_measurement_deadline_remains_active_after_log_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            meter = probe.Metrics(Path(directory)/'capture', .05)
            stop = threading.Event()
            meter.stop_controller = SimpleNamespace(event=stop)
            try:
                meter.begin()
                meter.error = OSError('synthetic disk failure')
                self.assertTrue(stop.wait(1))
            finally: meter.close()

    def test_analysis_excludes_the_partial_final_second(self):
        analysis_path = PATH.with_name('analyze_throughput.py')
        analysis_spec = importlib.util.spec_from_file_location('analysis', analysis_path)
        analysis = importlib.util.module_from_spec(analysis_spec)
        analysis_spec.loader.exec_module(analysis)
        with tempfile.TemporaryDirectory() as directory:
            prefix = Path(directory)/'capture'
            Path(str(prefix)+'.origin.json').write_text(json.dumps({'duration_seconds': 600}))
            Path(str(prefix)+'.seconds.jsonl').write_text(json.dumps({'second': 0, 'start_unix': 10, 'capture': 1})+'\n')
            events = [{'event':'capture','second':0,'elapsed_seconds':.5},
                      {'event':'capture','second':1,'elapsed_seconds':1.1}]
            Path(str(prefix)+'.events.jsonl').write_text(''.join(json.dumps(x)+'\n' for x in events))
            log = Path(directory)/'client.jsonl';log.write_text('')
            # The real recorder emits all counter keys, including zeros.
            row = {'second':0, 'start_unix':10, **{key:0 for key in (
                'capture','sample','sample_unique','request_started','response_ok',
                'batch_completed','slice_completed','slice_nonzero','qmp_event_items')}}
            row['capture']=1
            Path(str(prefix)+'.seconds.jsonl').write_text(json.dumps(row)+'\n')
            summary, _, _ = analysis.analyze(prefix, log, Path(directory)/'out')
            self.assertFalse(summary['complete_window'])
            self.assertEqual(summary['seconds_recorded'],1)
            self.assertEqual(summary['partial_bucket_events_excluded'],1)
            self.assertEqual(summary['counts']['capture'],1)

    def test_existing_prefix_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            prefix = Path(directory)/'capture'
            previous = Path(str(prefix)+'.origin.json')
            previous.write_text('previous')
            with self.assertRaises(FileExistsError):
                probe.Metrics(prefix, 1)
            self.assertEqual(previous.read_text(), 'previous')


if __name__ == '__main__':
    unittest.main()

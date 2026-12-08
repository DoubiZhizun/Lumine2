"""Cross-platform loading selection without a GPU or model checkpoint."""
import ast
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

from sash import config


SOURCE = Path(__file__).resolve().parents[1] / 'sash' / 'engine.py'


class WeightBackendTests(unittest.TestCase):
    def setUp(self):
        environment = patch.dict(os.environ, {}, clear=True)
        environment.start()
        self.addCleanup(environment.stop)

    def test_auto_preserves_linux_cuda_aio_and_selects_native_paths(self):
        for platform, rocm, expected in (
                ('linux', False, 'instanttensor'),
                ('linux', True, 'safetensors'),
                ('win32', False, 'safetensors')):
            with self.subTest(platform=platform, rocm=rocm):
                self.assertEqual(config.resolve_weight_load_backend(platform=platform, is_rocm=rocm), expected)

    def test_explicit_portable_backends_are_preserved(self):
        for backend in ('streaming', 'safetensors'):
            with patch.dict(os.environ, {'WEIGHT_LOAD_BACKEND': backend}):
                for platform, rocm in (('linux', False), ('linux', True), ('win32', False)):
                    self.assertEqual(config.resolve_weight_load_backend(platform=platform, is_rocm=rocm), backend)

    def test_explicit_aio_on_unsupported_platform_fails_instead_of_falling_back(self):
        with patch.dict(os.environ, {'WEIGHT_LOAD_BACKEND': 'instanttensor'}):
            for platform, rocm in (('win32', False), ('linux', True)):
                with self.subTest(platform=platform, rocm=rocm), self.assertRaisesRegex(ValueError, 'Linux CUDA'):
                    config.resolve_weight_load_backend(platform=platform, is_rocm=rocm)

    def namespace(self, backend):
        # Execute the actual dispatcher; importing engine itself initializes CUDA.
        tree = ast.parse(SOURCE.read_text())
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'load_weights')
        checkpoint = MagicMock(num_shards=2)
        checkpoint.__enter__.return_value = checkpoint
        ns = dict(config=SimpleNamespace(resolve_weight_load_backend=lambda: backend),
                  TP_SIZE=1, TP_RANK=0, _WEIGHT_CHUNK_BYTES=1024,
                  _load_weights_instanttensor=Mock(return_value=object()),
                  StreamingCheckpoint=Mock(return_value=checkpoint),
                  _load_weights_from_checkpoint=Mock(return_value=object()),
                  _load_weights_safetensors=Mock(return_value=object()),
                  _release_loading_memory=Mock())
        exec(compile(ast.Module(body=[function], type_ignores=[]), str(SOURCE), 'exec'), ns)
        return ns

    def test_all_three_paths_dispatch_once_and_release_loading_memory(self):
        targets = {'instanttensor': '_load_weights_instanttensor',
                   'streaming': '_load_weights_from_checkpoint',
                   'safetensors': '_load_weights_safetensors'}
        for backend, target in targets.items():
            with self.subTest(backend=backend):
                ns = self.namespace(backend)
                self.assertIs(ns['load_weights']('/checkpoint', tp_rank=1, tp_size=2), ns[target].return_value)
                ns[target].assert_called_once()
                for other in set(targets.values()) - {target}:
                    ns[other].assert_not_called()
                ns['_release_loading_memory'].assert_called_once_with()

    def test_aio_load_failure_does_not_try_another_backend(self):
        ns = self.namespace('instanttensor')
        ns['_load_weights_instanttensor'].side_effect = RuntimeError('direct I/O failed')
        with self.assertRaisesRegex(RuntimeError, 'direct I/O failed'):
            ns['load_weights']('/checkpoint')
        ns['StreamingCheckpoint'].assert_not_called()
        ns['_load_weights_safetensors'].assert_not_called()
        ns['_release_loading_memory'].assert_called_once_with()


if __name__ == '__main__':
    unittest.main()

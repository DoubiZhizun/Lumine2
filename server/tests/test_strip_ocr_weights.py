"""An OCR dependency wheel must not smuggle model weights into an image."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import strip_ocr_weights


class StripOCRWeightsTests(unittest.TestCase):
    def test_removes_bundled_models_and_keeps_package_code(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)/'rapidocr';models=root/'models';models.mkdir(parents=True)
            code=root/'__init__.py';code.write_text('# code')
            for name in ('det.onnx','rec.onnx','cls.onnx'):(models/name).write_bytes(b'weight')
            with patch('strip_ocr_weights.importlib.util.find_spec',return_value=SimpleNamespace(origin=str(code))):
                strip_ocr_weights.main()
            self.assertEqual(code.read_text(),'# code')
            self.assertFalse(list(models.iterdir()))

    def test_refuses_model_directory_symlink(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)/'rapidocr';root.mkdir()
            (root/'models').symlink_to(Path(folder))
            with patch('strip_ocr_weights.importlib.util.find_spec',return_value=SimpleNamespace(origin=str(root/'__init__.py'))):
                with self.assertRaisesRegex(RuntimeError,'symlink'):strip_ocr_weights.main()


if __name__=='__main__':unittest.main()

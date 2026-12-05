"""GPU checks that bounded weight loading preserves quantization semantics."""

from pathlib import Path
import tempfile
import unittest

import torch
from safetensors.torch import save_file

from sash.checkpoint_reader import StreamingCheckpoint


@unittest.skipUnless(torch.cuda.is_available(), "requires a CUDA GPU")
class StreamedWeightRegionTests(unittest.TestCase):
    def test_chunked_fp8_quantization_matches_legacy_global_amax(self):
        from sash import engine

        source = torch.randn(257, 4096, dtype=torch.float32).to(torch.bfloat16)
        expected, expected_scale = engine.fp8_quant_w(
            source.to(device=engine.DEVICE, dtype=engine.DTYPE)
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            save_file({"weight": source}, str(root / "model.safetensors"))
            old_budget = engine._WEIGHT_CHUNK_BYTES
            engine._WEIGHT_CHUNK_BYTES = 1 << 20
            try:
                with StreamingCheckpoint(root) as checkpoint:
                    actual, actual_scale = engine._load_fp8_region(checkpoint, "weight")
            finally:
                engine._WEIGHT_CHUNK_BYTES = old_budget

        self.assertTrue(torch.equal(
            actual.view(torch.uint8),
            expected.view(torch.uint8),
        ))
        self.assertTrue(torch.equal(actual_scale, expected_scale))


if __name__ == "__main__":
    unittest.main()

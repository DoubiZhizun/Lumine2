"""Tests for bounded safetensors checkpoint access."""

from pathlib import Path
import tempfile
import unittest

import torch
from safetensors.torch import save_file

from sash.checkpoint_reader import StreamingCheckpoint


class StreamingCheckpointTests(unittest.TestCase):
    def test_indexes_shards_lazily_and_last_duplicate_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            save_file(
                {
                    "shared": torch.tensor([1], dtype=torch.int32),
                    "first": torch.tensor([10], dtype=torch.int32),
                },
                str(root / "model-00001-of-00002.safetensors"),
            )
            save_file(
                {
                    "shared": torch.tensor([2], dtype=torch.int32),
                    "matrix": torch.arange(96 * 8, dtype=torch.float32).reshape(96, 8),
                },
                str(root / "model-00002-of-00002.safetensors"),
            )

            with StreamingCheckpoint(root) as checkpoint:
                self.assertEqual(checkpoint.num_shards, 2)
                self.assertEqual(set(checkpoint), {"shared", "first", "matrix"})
                self.assertEqual(int(checkpoint["shared"].item()), 2)
                self.assertEqual(checkpoint.shape("matrix"), (96, 8))

                plan = checkpoint.row_plan(
                    "matrix", max_bytes=7 * 8 * 4, start=5, stop=90,
                )
                self.assertEqual(plan.rows_per_chunk, 7)
                self.assertEqual(plan.ranges[0], (5, 12))
                self.assertEqual(plan.ranges[-1], (89, 90))

                chunks = list(checkpoint.iter_rows(
                    "matrix", max_bytes=7 * 8 * 4, start=5, stop=90,
                ))
                rebuilt = torch.cat([chunk.data for chunk in chunks], dim=0)
                torch.testing.assert_close(
                    rebuilt,
                    checkpoint["matrix"][5:90],
                )
                self.assertTrue(all(
                    chunk.data.numel() * chunk.data.element_size() <= 7 * 8 * 4
                    for chunk in chunks
                ))

            with self.assertRaises(RuntimeError):
                checkpoint.shape("matrix")

    def test_missing_checkpoint_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(FileNotFoundError, r"\*\.safetensors"):
                StreamingCheckpoint(tmp)


if __name__ == "__main__":
    unittest.main()

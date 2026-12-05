"""GPU tests for InstantTensor's unbuffered AIO checkpoint adapter."""

import os
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import torch
from safetensors.torch import save_file

from sash.checkpoint_reader import StreamingCheckpoint
from sash.instant_checkpoint import InstantTensorCheckpoint


MODEL_PATH = Path(os.environ.get("MODEL_PATH", ""))


@unittest.skipUnless(
    os.name == "posix" and torch.cuda.is_available(),
    "InstantTensor direct I/O requires Linux and a CUDA device",
)
class InstantTensorCheckpointTests(unittest.TestCase):
    def test_aio_stream_matches_safetensors_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # The odd-sized BF16 tensor forces following tensors to start at
            # non-page-aligned file offsets.
            tensors = {
                "a_odd": torch.arange(6145, dtype=torch.float32).to(torch.bfloat16),
                "large": torch.randn(2 * 1024 * 1024, dtype=torch.float32).to(
                    torch.bfloat16
                ),
                "matrix": torch.randn(1024, 1024, dtype=torch.float32).to(
                    torch.bfloat16
                ),
            }
            path = root / "sample.safetensors"
            save_file(tensors, str(path))

            with path.open("rb") as handle:
                header_size = struct.unpack("<Q", handle.read(8))[0]
                header = json.loads(handle.read(header_size))
            data_start = 8 + header_size
            file_offsets = {
                key: data_start + value["data_offsets"][0]
                for key, value in header.items()
                if key != "__metadata__"
            }
            self.assertEqual(set(file_offsets), set(tensors))
            self.assertTrue(any(offset % 4096 for offset in file_offsets.values()))

            direct = {}
            with InstantTensorCheckpoint(
                root,
                device=torch.device("cuda"),
                buffer_size=16 << 20,
                chunk_size=64 << 10,
                io_depth=2,
                max_free_mem_usage=0.5,
            ) as checkpoint:
                self.assertEqual(checkpoint._loader.backend.name, "AIO")
                for key, tensor in checkpoint.tensors():
                    self.assertTrue(tensor.is_contiguous())
                    direct[key] = tensor.clone()
                    del tensor

            with StreamingCheckpoint(root) as legacy:
                expected = {key: legacy[key].contiguous() for key in tensors}

            self.assertEqual(set(direct), set(tensors))
            for key in tensors:
                actual = direct[key]
                expected_tensor = expected[key]
                self.assertEqual(actual.dtype, expected_tensor.dtype)
                self.assertEqual(tuple(actual.shape), tuple(expected_tensor.shape))
                self.assertTrue(
                    torch.equal(
                        actual.cpu().contiguous().view(torch.uint8),
                        expected_tensor.view(torch.uint8),
                    )
                )

    @unittest.skipUnless(os.path.isdir("/dev/shm"), "/dev/shm is unavailable")
    def test_aio_failure_is_explicit_without_buffered_fallback(self):
        with tempfile.TemporaryDirectory(dir="/dev/shm") as tmp:
            root = Path(tmp)
            save_file(
                {"weight": torch.ones(16, dtype=torch.bfloat16)},
                str(root / "sample.safetensors"),
            )
            with self.assertRaisesRegex(RuntimeError, "fallback|falling back"):
                with InstantTensorCheckpoint(
                    root,
                    device=torch.device("cuda"),
                    buffer_size=1 << 20,
                    chunk_size=4096,
                    io_depth=1,
                    max_free_mem_usage=0.5,
                ):
                    pass

    @unittest.skipUnless(
        os.environ.get("MODEL_PATH") and (MODEL_PATH / "config.json").is_file(),
        "requires MODEL_PATH for engine geometry",
    )
    def test_loader_dispatch_never_falls_back_from_instanttensor(self):
        from sash import engine

        streaming_open = MagicMock()
        with (
            patch.dict(os.environ, {"WEIGHT_LOAD_BACKEND": "instanttensor"}),
            patch.object(
                engine,
                "_load_weights_instanttensor",
                side_effect=RuntimeError("AIO failed"),
            ) as direct,
            patch.object(engine, "StreamingCheckpoint", streaming_open),
        ):
            with self.assertRaisesRegex(RuntimeError, "AIO failed"):
                engine.load_weights("/does/not/matter")
        direct.assert_called_once()
        streaming_open.assert_not_called()

    @unittest.skipUnless(
        os.environ.get("MODEL_PATH") and (MODEL_PATH / "config.json").is_file(),
        "requires MODEL_PATH for engine geometry",
    )
    def test_explicit_streaming_rollback(self):
        from sash import engine

        checkpoint = MagicMock()
        checkpoint.__len__.return_value = 1
        checkpoint.__enter__.return_value = checkpoint
        checkpoint.__exit__.return_value = False
        checkpoint.num_shards = 1
        sentinel = object()
        with (
            patch.dict(os.environ, {"WEIGHT_LOAD_BACKEND": "streaming"}),
            patch.object(engine, "StreamingCheckpoint", return_value=checkpoint),
            patch.object(
                engine, "_load_weights_from_checkpoint", return_value=sentinel
            ) as streaming,
            patch.object(engine, "_load_weights_instanttensor") as direct,
        ):
            self.assertIs(engine.load_weights("/models/test"), sentinel)
        streaming.assert_called_once()
        direct.assert_not_called()


if __name__ == "__main__":
    unittest.main()

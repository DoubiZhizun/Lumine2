"""InstantTensor direct-I/O adapter for ordered, zero-copy weight streaming."""

from __future__ import annotations

from importlib import metadata
import os
from pathlib import Path
from typing import Iterator

import torch


class InstantTensorCheckpoint:
    """Open all safetensors shards with InstantTensor's unbuffered AIO backend.

    InstantTensor exposes tensors in file order rather than random-access key
    lookup. Each yielded tensor is a view into its reusable device ring buffer,
    so callers must consume it before requesting the next tensor.
    """

    def __init__(
        self,
        directory: str | Path,
        *,
        device: torch.device,
        buffer_size: int,
        chunk_size: int,
        io_depth: int,
        max_free_mem_usage: float,
    ):
        self.directory = Path(directory)
        device = torch.device(device)
        if device.type != "cuda":
            raise ValueError("InstantTensor requires a CUDA device")
        if device.index is None:
            device = torch.device("cuda", torch.cuda.current_device())
        self.shard_paths = tuple(sorted(self.directory.glob("*.safetensors")))
        if not self.shard_paths:
            raise FileNotFoundError(
                f"No *.safetensors files found in model directory {self.directory}"
            )
        if buffer_size <= 0 or chunk_size <= 0:
            raise ValueError(
                "InstantTensor buffer_size and chunk_size must be positive"
            )
        if not 1 <= io_depth <= 1024:
            raise ValueError("InstantTensor io_depth must be in [1, 1024]")
        if not 0 < max_free_mem_usage <= 1:
            raise ValueError("InstantTensor max_free_mem_usage must be in (0, 1]")

        # Direct I/O owns all staging buffers. Never retain the pinned host cache
        # after this load unless an operator explicitly opted into it.
        os.environ.setdefault("INSTANTTENSOR_CACHE_BUFFER", "0")

        try:
            from instanttensor import Backend, safe_open as instant_safe_open
        except (ImportError, OSError) as exc:
            raise RuntimeError(
                "InstantTensor direct I/O is unavailable. Install the pinned "
                "instanttensor dependency and libaio1, or set "
                "WEIGHT_LOAD_BACKEND=streaming explicitly."
            ) from exc

        self._Backend = Backend
        self.version = metadata.version("instanttensor")
        self.requested_buffer_size = buffer_size
        self.requested_chunk_size = chunk_size
        self.requested_io_depth = io_depth
        try:
            self._loader = instant_safe_open(
                [str(path) for path in self.shard_paths],
                framework="pt",
                device=device,
                buffer_size=buffer_size,
                chunk_size=chunk_size,
                io_depth=io_depth,
                max_free_mem_usage=max_free_mem_usage,
                load_now=False,
                copy=False,
                backend=Backend.AIO,
            )
        except Exception as exc:
            raise RuntimeError(
                "InstantTensor Backend.AIO direct I/O could not be opened. "
                "It is not falling back to buffered I/O; use "
                "WEIGHT_LOAD_BACKEND=streaming only as an explicit rollback."
            ) from exc
        self._entered = False

    @property
    def num_shards(self) -> int:
        return len(self.shard_paths)

    def keys(self) -> list[str]:
        return self._loader.keys()

    def tensors(self) -> Iterator[tuple[str, torch.Tensor]]:
        return self._loader.tensors()

    def __enter__(self):
        try:
            self._loader.__enter__()
            actual_backend = self._loader.backend
        except Exception as exc:
            if self._loader.loader_handle is not None:
                try:
                    self._loader.__exit__(None, None, None)
                except Exception:
                    pass
            raise RuntimeError(
                "InstantTensor failed while initialising Backend.AIO direct I/O. "
                "No buffered or mmap fallback was requested."
            ) from exc
        if actual_backend != self._Backend.AIO:
            self._loader.__exit__(None, None, None)
            raise RuntimeError(
                f"InstantTensor selected {actual_backend!r}, expected Backend.AIO; "
                "refusing to claim direct I/O"
            )
        self._entered = True
        print(
            "[weights] backend=instanttensor "
            f"version={self.version} io=AIO"
            f" device={self._loader.device}"
            f" buffer={self._loader.buffer_size >> 20}MiB"
            f" chunk={self._loader.chunk_size >> 10}KiB"
            f" io_depth={self._loader.io_depth}"
            f" host_staging={(self._loader.chunk_size * self._loader.io_depth) >> 20}MiB"
            " copy=False cache_buffer=0",
            flush=True,
        )
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        if self._entered:
            self._loader.__exit__(exc_type, exc_value, traceback)
            self._entered = False
        return False

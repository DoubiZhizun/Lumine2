"""Bounded, lazy access to sharded safetensors checkpoints.

The loader deliberately keeps tensor payloads out of its long-lived state.  It
indexes keys once, materializes only the requested row range, and optionally
prefetches one bounded block while the caller processes the current block.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import math
from pathlib import Path
from typing import Iterator

from safetensors import safe_open
import torch


_DTYPES = {
    "BOOL": torch.bool,
    "U8": torch.uint8,
    "I8": torch.int8,
    "I16": torch.int16,
    "I32": torch.int32,
    "I64": torch.int64,
    "F16": torch.float16,
    "BF16": torch.bfloat16,
    "F32": torch.float32,
    "F64": torch.float64,
    "F8_E4M3": torch.float8_e4m3fn,
    "F8_E5M2": torch.float8_e5m2,
}


@dataclass(frozen=True)
class RowChunkPlan:
    """A bounded row-wise traversal over one rank-2 tensor."""

    shape: tuple[int, int]
    dtype: torch.dtype
    rows_per_chunk: int
    ranges: tuple[tuple[int, int], ...]


@dataclass
class RowChunk:
    start: int
    stop: int
    data: torch.Tensor


class StreamingCheckpoint:
    """Index a checkpoint without retaining tensor data.

    Duplicate keys follow the sorted-shard, last-writer-wins behavior of the
    previous dictionary merge. File handles exist only for the duration of one
    metadata or payload read.
    """

    def __init__(self, directory: str | Path):
        self.directory = Path(directory)
        self.shard_paths = tuple(sorted(self.directory.glob("*.safetensors")))
        if not self.shard_paths:
            raise FileNotFoundError(
                f"No *.safetensors files found in model directory {self.directory}"
            )

        key_to_shard: dict[str, Path] = {}
        for shard_path in self.shard_paths:
            with safe_open(str(shard_path), framework="pt", device="cpu") as handle:
                for key in handle.keys():
                    key_to_shard[key] = shard_path
        self._key_to_shard = key_to_shard
        self._closed = False

    @property
    def num_shards(self) -> int:
        return len(self.shard_paths)

    def __len__(self) -> int:
        return len(self._key_to_shard)

    def __iter__(self):
        return iter(self._key_to_shard)

    def __contains__(self, key: str) -> bool:
        return key in self._key_to_shard

    def __getitem__(self, key: str) -> torch.Tensor:
        """Read one complete tensor on demand."""
        shard_path = self._shard_for(key)
        with safe_open(str(shard_path), framework="pt", device="cpu") as handle:
            return handle.get_tensor(key)

    def shape_and_dtype(self, key: str) -> tuple[tuple[int, ...], torch.dtype]:
        shard_path = self._shard_for(key)
        with safe_open(str(shard_path), framework="pt", device="cpu") as handle:
            tensor_slice = handle.get_slice(key)
            shape = tuple(int(v) for v in tensor_slice.get_shape())
            try:
                dtype_name = str(tensor_slice.get_dtype()).upper()
                dtype = _DTYPES[dtype_name]
            except (AttributeError, KeyError):
                dtype = self._probe_dtype(tensor_slice, shape)
            return shape, dtype

    def shape(self, key: str) -> tuple[int, ...]:
        return self.shape_and_dtype(key)[0]

    def iter_rows(
        self,
        key: str,
        max_bytes: int,
        *,
        start: int = 0,
        stop: int | None = None,
        prefetch: bool = True,
    ) -> Iterator[RowChunk]:
        """Yield materialized row blocks without exceeding a request budget.

        At most two blocks are resident: the current block held by the caller and
        one block being materialized by the producer thread.  A returned block is
        cloned while the safetensors handle is open, so no file mapping survives
        past the materialization call.
        """
        plan = self.row_plan(key, max_bytes, start=start, stop=stop)
        if not plan.ranges:
            return
        if not prefetch or len(plan.ranges) == 1:
            for row_start, row_stop in plan.ranges:
                yield RowChunk(row_start, row_stop,
                               self._materialize_rows(key, row_start, row_stop))
            return

        with ThreadPoolExecutor(max_workers=1,
                                thread_name_prefix="weight-prefetch") as executor:
            ranges = iter(plan.ranges)
            row_start, row_stop = next(ranges)
            pending = executor.submit(self._materialize_rows, key, row_start, row_stop)
            current_range = (row_start, row_stop)
            for next_range in ranges:
                current = pending.result()
                pending = executor.submit(self._materialize_rows, key, *next_range)
                yield RowChunk(current_range[0], current_range[1], current)
                del current
                current_range = next_range
            current = pending.result()
            yield RowChunk(current_range[0], current_range[1], current)
            del current

    def row_plan(
        self,
        key: str,
        max_bytes: int,
        *,
        start: int = 0,
        stop: int | None = None,
    ) -> RowChunkPlan:
        if max_bytes <= 0:
            raise ValueError("max_bytes must be positive")
        shape, dtype = self.shape_and_dtype(key)
        if len(shape) != 2:
            raise ValueError(f"{key}: row streaming requires a rank-2 tensor, got {shape}")
        rows, cols = shape
        start = int(start)
        stop = rows if stop is None else int(stop)
        if not (0 <= start <= stop <= rows):
            raise ValueError(f"{key}: invalid row range [{start}, {stop}) for {rows} rows")

        row_elements = max(1, cols)
        row_bytes = row_elements * max(1, dtype.itemsize)
        if row_bytes > max_bytes:
            raise ValueError(
                f"{key}: one row is {row_bytes} bytes, exceeding the {max_bytes}-byte "
                "streaming budget"
            )
        rows_per_chunk = max(1, max_bytes // row_bytes)
        count = stop - start
        ranges = tuple(
            (offset, min(offset + rows_per_chunk, stop))
            for offset in range(start, stop, rows_per_chunk)
        ) if count else ()
        return RowChunkPlan((rows, cols), dtype, rows_per_chunk, ranges)

    def close(self) -> None:
        if not self._closed:
            self._key_to_shard.clear()
            self.shard_paths = ()
            self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
        return False

    def _shard_for(self, key: str) -> Path:
        if self._closed:
            raise RuntimeError("StreamingCheckpoint is closed")
        try:
            return self._key_to_shard[key]
        except KeyError:
            raise KeyError(key) from None

    def _materialize_rows(self, key: str, start: int, stop: int) -> torch.Tensor:
        shard_path = self._shard_for(key)
        with safe_open(str(shard_path), framework="pt", device="cpu") as handle:
            # clone() is intentional: the returned chunk must own its storage
            # after the safetensors handle and file mapping are closed.
            return handle.get_slice(key)[start:stop].clone()

    @staticmethod
    def _probe_dtype(tensor_slice, shape: tuple[int, ...]) -> torch.dtype:
        if not shape or not math.prod(shape):
            raise ValueError("Cannot infer dtype for an empty tensor without dtype metadata")
        probe = tensor_slice[(slice(0, 1),) + (slice(None),) * (len(shape) - 1)]
        return probe.dtype

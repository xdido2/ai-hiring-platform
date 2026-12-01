"""Filesystem (or in-memory) storage for tests and single-process dev."""

from __future__ import annotations

import asyncio
import hashlib
import time
from pathlib import Path


class LocalStorage:
    def __init__(self, root: str | None = None) -> None:
        # root=None keeps everything in memory: the unit/integration default.
        self._root = Path(root) if root else None
        self._memory: dict[tuple[str, str], bytes] = {}
        self.fail_puts = False  # tests flip this to simulate EC-D-01

    def _path(self, bucket: str, key: str) -> Path:
        assert self._root is not None
        path = (self._root / bucket / key).resolve()
        if not str(path).startswith(str(self._root.resolve())):
            raise ValueError("key escapes the storage root")
        return path

    async def ping(self) -> None:
        return None

    async def ensure_buckets(self, *buckets: str) -> None:
        if self._root is not None:
            for bucket in buckets:
                (self._root / bucket).mkdir(parents=True, exist_ok=True)

    async def put(self, bucket: str, key: str, data: bytes, content_type: str) -> None:
        if self.fail_puts:
            raise ConnectionError("storage unavailable (simulated)")
        if self._root is None:
            self._memory[(bucket, key)] = data
            return
        path = self._path(bucket, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(path.write_bytes, data)

    async def get(self, bucket: str, key: str) -> bytes:
        if self._root is None:
            try:
                return self._memory[(bucket, key)]
            except KeyError:
                raise FileNotFoundError(f"{bucket}/{key}") from None
        return await asyncio.to_thread(self._path(bucket, key).read_bytes)

    async def exists(self, bucket: str, key: str) -> bool:
        if self._root is None:
            return (bucket, key) in self._memory
        return self._path(bucket, key).exists()

    async def delete(self, bucket: str, key: str) -> None:
        if self._root is None:
            self._memory.pop((bucket, key), None)
        else:
            self._path(bucket, key).unlink(missing_ok=True)

    async def presigned_get(
        self, bucket: str, key: str, *, ttl_sec: int, download_name: str, content_type: str
    ) -> str:
        expires = int(time.time()) + ttl_sec
        signature = hashlib.sha256(f"{bucket}/{key}/{expires}".encode()).hexdigest()[:16]
        return f"local://{bucket}/{key}?expires={expires}&sig={signature}"

    def keys(self, bucket: str) -> list[str]:
        return sorted(key for (b, key) in self._memory if b == bucket)

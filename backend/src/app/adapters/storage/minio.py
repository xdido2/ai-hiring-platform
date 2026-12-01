"""MinIO (any S3-compatible store) via the official SDK.

The SDK is synchronous, so every call runs in a worker thread; it must never
block the event loop that is also carrying a live interview's audio frames.
"""

from __future__ import annotations

import asyncio
import io
from datetime import timedelta

from minio import Minio
from minio.error import S3Error


class MinioStorage:
    def __init__(
        self,
        *,
        endpoint: str,
        access_key: str,
        secret_key: str,
        secure: bool,
        public_endpoint: str | None = None,
    ) -> None:
        # region is fixed so the client never makes a GetBucketLocation call,
        # which matters for the presigning client below: it may not be able
        # to reach `public_endpoint` from inside the container at all.
        self._client = Minio(
            endpoint,
            access_key=access_key,
            secret_key=secret_key,
            secure=secure,
            region="us-east-1",
        )
        self._signer = Minio(
            public_endpoint or endpoint,
            access_key=access_key,
            secret_key=secret_key,
            secure=secure,
            region="us-east-1",
        )

    async def ping(self) -> None:
        await asyncio.to_thread(self._client.list_buckets)

    async def ensure_buckets(self, *buckets: str) -> None:
        for bucket in buckets:
            if not await asyncio.to_thread(self._client.bucket_exists, bucket):
                await asyncio.to_thread(self._client.make_bucket, bucket)

    async def put(self, bucket: str, key: str, data: bytes, content_type: str) -> None:
        # Overwrite, never append (EC-N-10): a redelivered finalize job writes
        # the same object again.
        await asyncio.to_thread(
            self._client.put_object,
            bucket,
            key,
            io.BytesIO(data),
            len(data),
            content_type=content_type,
        )

    async def get(self, bucket: str, key: str) -> bytes:
        def _read() -> bytes:
            response = self._client.get_object(bucket, key)
            try:
                return response.read()
            finally:
                response.close()
                response.release_conn()

        return await asyncio.to_thread(_read)

    async def exists(self, bucket: str, key: str) -> bool:
        try:
            await asyncio.to_thread(self._client.stat_object, bucket, key)
        except S3Error as error:
            if error.code in {"NoSuchKey", "NoSuchObject", "NotFound"}:
                return False
            raise
        return True

    async def delete(self, bucket: str, key: str) -> None:
        await asyncio.to_thread(self._client.remove_object, bucket, key)

    async def presigned_get(
        self, bucket: str, key: str, *, ttl_sec: int, download_name: str, content_type: str
    ) -> str:
        safe_name = "".join(c for c in download_name if c.isalnum() or c in "._-") or "file"
        return await asyncio.to_thread(
            self._signer.presigned_get_object,
            bucket,
            key,
            expires=timedelta(seconds=ttl_sec),
            response_headers={
                # SEC-15: an uploaded HTML or SVG downloads, it never renders.
                "response-content-disposition": f'attachment; filename="{safe_name}"',
                "response-content-type": content_type,
            },
        )

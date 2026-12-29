"""Private object storage abstraction (local disk for development, S3-compatible in production)."""
from __future__ import annotations

import os
import shutil
from pathlib import Path
from urllib.parse import urlencode

from app.core.config import settings
from app.core.security import make_signed_params


class LocalStorage:
    def __init__(self, root: str):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if not str(p).startswith(str(self.root.resolve())):
            raise ValueError("invalid key")
        return p

    # multipart
    def write_part(self, upload_id: str, part: int, data: bytes) -> None:
        p = self._path(f"_parts/{upload_id}/{part:06d}")
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, p)

    def assemble(self, upload_id: str, total_parts: int, key: str) -> None:
        dest = self._path(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with open(dest, "wb") as out:
            for i in range(total_parts):
                with open(self._path(f"_parts/{upload_id}/{i:06d}"), "rb") as f:
                    shutil.copyfileobj(f, out)
        self.abort(upload_id)

    def abort(self, upload_id: str) -> None:
        shutil.rmtree(self._path(f"_parts/{upload_id}"), ignore_errors=True)

    def put(self, key: str, data: bytes) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def local_path(self, key: str) -> Path:
        return self._path(key)

    def delete(self, key: str) -> None:
        try:
            self._path(key).unlink()
        except FileNotFoundError:
            pass

    def move(self, src: str, dest: str) -> None:
        d = self._path(dest)
        d.parent.mkdir(parents=True, exist_ok=True)
        os.replace(self._path(src), d)

    def signed_url(self, key: str, filename: str, inline: bool = False) -> str:
        params = make_signed_params(key)
        q = urlencode({"key": key, "name": filename, "inline": int(inline), **params})
        return f"{settings.backend_url}/api/v1/files/signed?{q}"


class S3Storage:
    def __init__(self):
        import boto3

        self.bucket = settings.s3_bucket
        self.s3 = boto3.client("s3", endpoint_url=settings.s3_endpoint_url or None, region_name=settings.s3_region,
                               aws_access_key_id=settings.s3_access_key or None, aws_secret_access_key=settings.s3_secret_key or None)
        self.presigner = self.s3
        if settings.s3_public_endpoint_url:
            from botocore.config import Config

            self.presigner = boto3.client("s3", endpoint_url=settings.s3_public_endpoint_url, region_name=settings.s3_region,
                                          aws_access_key_id=settings.s3_access_key or None,
                                          aws_secret_access_key=settings.s3_secret_key or None,
                                          config=Config(signature_version="s3v4", s3={"addressing_style": "path"}))
        self.tmp = Path(settings.local_storage_dir) / "_s3cache"
        self.tmp.mkdir(parents=True, exist_ok=True)
        self._mpu: dict[str, str] = {}

    # Parts are buffered on local disk by the API and streamed to S3 at completion so that
    # resumption works even if the API restarts between parts.
    def write_part(self, upload_id: str, part: int, data: bytes) -> None:
        p = self.tmp / "_parts" / upload_id / f"{part:06d}"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def assemble(self, upload_id: str, total_parts: int, key: str) -> None:
        parts_dir = self.tmp / "_parts" / upload_id
        mpu = self.s3.create_multipart_upload(Bucket=self.bucket, Key=key, ServerSideEncryption="AES256")
        etags = []
        try:
            # S3 needs >=5 MB parts except the last; merge small local parts into 8 MB+ S3 parts.
            buf, num = bytearray(), 1
            for i in range(total_parts):
                buf += (parts_dir / f"{i:06d}").read_bytes()
                if len(buf) >= 8 * 1024**2 or i == total_parts - 1:
                    r = self.s3.upload_part(Bucket=self.bucket, Key=key, PartNumber=num, UploadId=mpu["UploadId"], Body=bytes(buf))
                    etags.append({"ETag": r["ETag"], "PartNumber": num})
                    buf, num = bytearray(), num + 1
            self.s3.complete_multipart_upload(Bucket=self.bucket, Key=key, UploadId=mpu["UploadId"], MultipartUpload={"Parts": etags})
        except Exception:
            self.s3.abort_multipart_upload(Bucket=self.bucket, Key=key, UploadId=mpu["UploadId"])
            raise
        shutil.rmtree(parts_dir, ignore_errors=True)

    def abort(self, upload_id: str) -> None:
        shutil.rmtree(self.tmp / "_parts" / upload_id, ignore_errors=True)

    def put(self, key: str, data: bytes) -> None:
        self.s3.put_object(Bucket=self.bucket, Key=key, Body=data, ServerSideEncryption="AES256")

    def get(self, key: str) -> bytes:
        return self.s3.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def local_path(self, key: str) -> Path:
        p = self.tmp / "objects" / key
        if not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            self.s3.download_file(self.bucket, key, str(p))
        return p

    def delete(self, key: str) -> None:
        self.s3.delete_object(Bucket=self.bucket, Key=key)
        (self.tmp / "objects" / key).unlink(missing_ok=True)

    def move(self, src: str, dest: str) -> None:
        self.s3.copy_object(Bucket=self.bucket, Key=dest, CopySource={"Bucket": self.bucket, "Key": src}, ServerSideEncryption="AES256")
        self.delete(src)

    def signed_url(self, key: str, filename: str, inline: bool = False) -> str:
        disp = "inline" if inline else "attachment"
        return self.presigner.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": key, "ResponseContentDisposition": f'{disp}; filename="{filename}"'},
            ExpiresIn=settings.signed_url_ttl_seconds,
        )


_storage = None


def get_storage():
    global _storage
    if _storage is None:
        _storage = S3Storage() if settings.storage_backend == "s3" else LocalStorage(settings.local_storage_dir)
    return _storage

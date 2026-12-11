"""Off-chain evidence storage service (MinIO + AES-256-GCM encryption + SHA-256 integrity)."""

from __future__ import annotations

import io
import os
import re
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from minio import Minio
from minio.error import S3Error

from app.core.config import get_settings
from app.core.security import compute_sha256_bytes, decrypt_aes256_gcm, encrypt_aes256_gcm

# Allowed forensic evidence extensions & MIME prefixes (reject dangerous executables/scripts)
ALLOWED_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif", ".gif",
    ".mp4", ".mov", ".avi", ".mkv", ".webm",
    ".pdf", ".txt", ".csv", ".json", ".xml", ".log", ".eml", ".msg", ".mbox",
    ".doc", ".docx", ".xls", ".xlsx", ".zip", ".tar", ".gz", ".dd", ".e01", ".pcap", ".pcapng",
}

BLOCKED_EXTENSIONS = {".exe", ".dll", ".bat", ".cmd", ".ps1", ".sh", ".js", ".mjs", ".svg", ".html", ".htm", ".php"}

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]")


def sanitize_filename(filename: str | None) -> str:
    if not filename:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Filename is required.")
    base = Path(filename).name
    if not base or base in {".", ".."}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid filename.")
    cleaned = _SAFE_FILENAME_RE.sub("_", base)
    ext = Path(cleaned).suffix.lower()
    if ext in BLOCKED_EXTENSIONS or (ext and ext not in ALLOWED_EXTENSIONS) or not ext:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported or unsafe file extension '{ext or 'none'}'.",
        )
    return cleaned[:200]


async def read_validated_upload(file: UploadFile) -> tuple[str, str, bytes, str]:
    """Read upload with strict size limit, filename sanitization, and SHA-256 computation."""
    settings = get_settings()
    safe_name = sanitize_filename(file.filename)
    content_type = (file.content_type or "application/octet-stream").split(";")[0].strip().lower()
    if content_type in {"text/html", "image/svg+xml", "application/javascript", "text/javascript"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsafe MIME type rejected.")

    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > settings.MAX_UPLOAD_SIZE_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"File exceeds maximum allowed size ({settings.MAX_UPLOAD_SIZE_BYTES} bytes).",
            )
        chunks.append(chunk)

    if total == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file cannot be empty.")

    raw_bytes = b"".join(chunks)
    sha256_hex = compute_sha256_bytes(raw_bytes)
    return safe_name, content_type, raw_bytes, sha256_hex


class EvidenceStorageService:
    """Stores AES-256-GCM encrypted evidence off-chain in MinIO (or local vault in dev/test)."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self._minio_client: Minio | None = None

    def _get_minio(self) -> Minio:
        if self._minio_client is None:
            self._minio_client = Minio(
                self.settings.MINIO_ENDPOINT,
                access_key=self.settings.MINIO_ACCESS_KEY,
                secret_key=self.settings.MINIO_SECRET_KEY,
                secure=self.settings.MINIO_SECURE,
            )
        bucket = self.settings.MINIO_BUCKET_NAME
        if not self._minio_client.bucket_exists(bucket):
            self._minio_client.make_bucket(bucket)
        return self._minio_client

    def store_encrypted(self, case_id: str, evidence_code: str, safe_filename: str, raw_bytes: bytes) -> tuple[str, str, str]:
        object_key = f"cases/{case_id}/{evidence_code}/{uuid.uuid4()}_{safe_filename}.enc"
        aad = f"{case_id}:{evidence_code}".encode("utf-8")
        ciphertext, iv_b64 = encrypt_aes256_gcm(raw_bytes, aad=aad)
        bucket = self.settings.MINIO_BUCKET_NAME

        if self.settings.STORAGE_BACKEND == "minio":
            try:
                client = self._get_minio()
                client.put_object(
                    bucket,
                    object_key,
                    io.BytesIO(ciphertext),
                    length=len(ciphertext),
                    content_type="application/octet-stream",
                )
            except S3Error as exc:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Evidence storage service unavailable.",
                ) from exc
        else:
            vault_root = Path(self.settings.LOCAL_VAULT_DIR).resolve()
            dest = (vault_root / bucket / object_key).resolve()
            if vault_root not in dest.parents:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid storage path.")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(ciphertext)

        return bucket, object_key, iv_b64

    def retrieve_decrypted(self, bucket: str, object_key: str, iv_b64: str, case_id: str, evidence_code: str) -> bytes:
        aad = f"{case_id}:{evidence_code}".encode("utf-8")
        if self.settings.STORAGE_BACKEND == "minio":
            try:
                client = self._get_minio()
                resp = client.get_object(bucket, object_key)
                try:
                    ciphertext = resp.read()
                finally:
                    resp.close()
                    resp.release_conn()
            except S3Error as exc:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Encrypted evidence object not found in storage.",
                ) from exc
        else:
            vault_root = Path(self.settings.LOCAL_VAULT_DIR).resolve()
            target = (vault_root / bucket / object_key).resolve()
            if vault_root not in target.parents or not target.is_file():
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Encrypted evidence object not found.")
            ciphertext = target.read_bytes()

        return decrypt_aes256_gcm(ciphertext, iv_b64, aad=aad)

    def delete_object(self, bucket: str, object_key: str) -> None:
        """Best-effort rollback cleanup if DB registration fails after encrypted upload."""
        try:
            if self.settings.STORAGE_BACKEND == "minio":
                client = self._get_minio()
                client.remove_object(bucket, object_key)
            else:
                vault_root = Path(self.settings.LOCAL_VAULT_DIR).resolve()
                target = (vault_root / bucket / object_key).resolve()
                if vault_root in target.parents and target.is_file():
                    target.unlink()
        except Exception:
            pass

    def check_health(self) -> dict[str, str | bool]:
        if self.settings.STORAGE_BACKEND == "minio":
            try:
                client = self._get_minio()
                exists = client.bucket_exists(self.settings.MINIO_BUCKET_NAME)
                return {"backend": "minio", "healthy": bool(exists), "endpoint": self.settings.MINIO_ENDPOINT}
            except Exception as exc:
                return {"backend": "minio", "healthy": False, "endpoint": self.settings.MINIO_ENDPOINT, "error": type(exc).__name__}
        vault_root = Path(self.settings.LOCAL_VAULT_DIR).resolve()
        vault_root.mkdir(parents=True, exist_ok=True)
        return {"backend": "local", "healthy": vault_root.is_dir(), "endpoint": str(vault_root)}

"""Off-chain evidence storage service (MinIO + AES-256-GCM encryption + SHA-256 + content validation)."""

from __future__ import annotations

import inspect
import io
import json
import os
import re
import uuid
import zipfile
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from minio import Minio
from minio.error import S3Error
import urllib3
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.security import compute_sha256_bytes, decrypt_aes256_gcm, encrypt_aes256_gcm
from app.db import session as db_session
from app.db.models import EncryptedObject

# Allowed forensic evidence extensions & MIME prefixes (reject dangerous executables/scripts)
ALLOWED_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif", ".gif",
    ".mp4", ".mov", ".avi", ".mkv", ".webm",
    ".pdf", ".txt", ".csv", ".json", ".xml", ".log", ".eml", ".msg", ".mbox",
    ".doc", ".docx", ".xls", ".xlsx", ".zip", ".tar", ".gz", ".dd", ".e01", ".pcap", ".pcapng",
}

BLOCKED_EXTENSIONS = {".exe", ".dll", ".bat", ".cmd", ".ps1", ".sh", ".js", ".mjs", ".svg", ".html", ".htm", ".php"}

BLOCKED_MIME_TYPES = {
    "text/html",
    "image/svg+xml",
    "application/javascript",
    "text/javascript",
    "application/x-msdownload",
    "application/x-dosexec",
    "application/x-sh",
    "application/x-httpd-php",
}

EXPECTED_MIME_PREFIXES: dict[str, tuple[str, ...]] = {
    ".png": ("image/png", "application/octet-stream"),
    ".jpg": ("image/jpeg", "image/jpg", "application/octet-stream"),
    ".jpeg": ("image/jpeg", "image/jpg", "application/octet-stream"),
    ".webp": ("image/webp", "application/octet-stream"),
    ".bmp": ("image/bmp", "image/x-ms-bmp", "application/octet-stream"),
    ".tiff": ("image/tiff", "application/octet-stream"),
    ".tif": ("image/tiff", "application/octet-stream"),
    ".gif": ("image/gif", "application/octet-stream"),
    ".pdf": ("application/pdf", "application/x-pdf", "application/octet-stream"),
    ".doc": ("application/msword", "application/octet-stream"),
    ".docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "application/zip", "application/octet-stream"),
    ".xls": ("application/vnd.ms-excel", "application/octet-stream"),
    ".xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "application/zip", "application/octet-stream"),
    ".txt": ("text/plain", "application/octet-stream"),
    ".log": ("text/plain", "text/x-log", "application/octet-stream"),
    ".csv": ("text/csv", "application/csv", "text/plain", "application/vnd.ms-excel", "application/octet-stream"),
    ".json": ("application/json", "text/json", "text/plain", "application/octet-stream"),
    ".xml": ("application/xml", "text/xml", "text/plain", "application/octet-stream"),
    ".zip": ("application/zip", "application/x-zip-compressed", "application/octet-stream"),
}

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]")
_EXEC_MAGIC_HEADERS = (b"MZ", b"\x7fELF", b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf", b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe")
_OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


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


def validate_file_content(ext: str, content_type: str, raw_bytes: bytes) -> None:
    """Verify MIME compatibility, reject disguised executables/HTML, and check magic bytes / structure."""
    if content_type in BLOCKED_MIME_TYPES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsafe MIME type rejected.")

    allowed_mimes = EXPECTED_MIME_PREFIXES.get(ext)
    if allowed_mimes and content_type not in allowed_mimes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"MIME type '{content_type}' does not match '{ext}' file extension.",
        )

    # Disguised executable protection across standard documents, images, text, and archives
    if ext not in {".dd", ".e01", ".pcap", ".pcapng"} and raw_bytes.startswith(_EXEC_MAGIC_HEADERS):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Executable payload signature detected inside uploaded file.",
        )

    if ext == ".pdf":
        if not raw_bytes.lstrip().startswith(b"%PDF-"):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed PDF file (missing %PDF- signature).")
    elif ext == ".png":
        if not raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed PNG image header.")
    elif ext in {".jpg", ".jpeg"}:
        if not raw_bytes.startswith(b"\xff\xd8\xff"):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed JPEG image header.")
    elif ext == ".gif":
        if not (raw_bytes.startswith(b"GIF87a") or raw_bytes.startswith(b"GIF89a")):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed GIF image header.")
    elif ext == ".webp":
        if len(raw_bytes) < 12 or not (raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WEBP"):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed WEBP image header.")
    elif ext == ".bmp":
        if not raw_bytes.startswith(b"BM"):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed BMP image header.")
    elif ext in {".tiff", ".tif"}:
        if not (raw_bytes.startswith(b"II*\x00") or raw_bytes.startswith(b"MM\x00*")):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed TIFF image header.")
    elif ext in {".doc", ".xls", ".msg"}:
        if not raw_bytes.startswith(_OLE2_MAGIC):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Malformed {ext.upper().lstrip('.')} document (invalid compound file header).",
            )
    elif ext in {".docx", ".xlsx"}:
        try:
            with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
                names = set(zf.namelist())
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Malformed {ext.upper().lstrip('.')} archive structure.",
            ) from exc
        if "[Content_Types].xml" not in names:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid {ext.upper().lstrip('.')} container (missing [Content_Types].xml).",
            )
        expected_dir = "word/" if ext == ".docx" else "xl/"
        if not any(n.startswith(expected_dir) for n in names):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid {ext.upper().lstrip('.')} archive contents.",
            )
    elif ext == ".zip":
        if not zipfile.is_zipfile(io.BytesIO(raw_bytes)):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed ZIP archive.")
    elif ext in {".txt", ".csv", ".log", ".json", ".xml"}:
        sample = raw_bytes[:8192]
        has_utf16_bom = sample.startswith((b"\xff\xfe", b"\xfe\xff"))
        if not has_utf16_bom and b"\x00" in sample:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Binary NUL bytes not permitted in {ext} file.")
        try:
            decoded = raw_bytes.decode("utf-16" if has_utf16_bom else "utf-8")
        except UnicodeDecodeError:
            try:
                decoded = raw_bytes.decode("latin-1")
            except UnicodeDecodeError as exc:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid text encoding.") from exc
        stripped = decoded.lstrip().lower()
        if ext in {".txt", ".csv", ".log"} and (stripped.startswith("<!doctype html") or stripped.startswith("<html") or stripped.startswith("<script")):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Active HTML/script payload rejected in text upload.")
        if ext == ".json":
            try:
                json.loads(decoded)
            except Exception as exc:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed JSON document.") from exc
        if ext == ".xml":
            if "<!entity" in stripped:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="External/DTD ENTITY declarations are forbidden in XML.")
            if "<" not in decoded or ">" not in decoded:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed XML document.")


async def read_validated_upload(file: UploadFile) -> tuple[str, str, bytes, str]:
    """Read upload with strict size limit, filename sanitization, content inspection, and SHA-256 computation."""
    settings = get_settings()
    safe_name = sanitize_filename(file.filename)
    ext = Path(safe_name).suffix.lower()
    content_type = (file.content_type or "application/octet-stream").split(";")[0].strip().lower()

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
    validate_file_content(ext, content_type, raw_bytes)
    sha256_hex = compute_sha256_bytes(raw_bytes)
    return safe_name, content_type, raw_bytes, sha256_hex


class EvidenceStorageService:
    """Stores AES-256-GCM encrypted evidence off-chain in MinIO (or local vault in dev/test)."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self._minio_client: Minio | None = None

    def _build_minio_client(self, *, connect_timeout: float = 3.0, read_timeout: float = 30.0) -> Minio:
        kwargs: dict = {
            "access_key": self.settings.MINIO_ACCESS_KEY,
            "secret_key": self.settings.MINIO_SECRET_KEY,
            "secure": self.settings.MINIO_SECURE,
            "region": self.settings.MINIO_REGION.strip() or None,
        }
        sig = inspect.signature(Minio.__init__).parameters
        if "http_client" in sig or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.values()):
            kwargs["http_client"] = urllib3.PoolManager(
                timeout=urllib3.Timeout(connect=connect_timeout, read=read_timeout),
                retries=urllib3.Retry(total=1, backoff_factor=0.2),
            )
        return Minio(self.settings.MINIO_ENDPOINT, **kwargs)

    def _get_minio(self) -> Minio:
        if self._minio_client is None:
            self._minio_client = self._build_minio_client()
        bucket = self.settings.MINIO_BUCKET_NAME
        if not self._minio_client.bucket_exists(bucket):
            self._minio_client.make_bucket(bucket)
        return self._minio_client

    def store_encrypted(self, case_id: str, evidence_code: str, safe_filename: str, raw_bytes: bytes) -> tuple[str, str, str]:
        object_key = f"cases/{case_id}/{evidence_code}/{uuid.uuid4()}_{safe_filename}.enc"
        aad = f"{case_id}:{evidence_code}".encode("utf-8")
        ciphertext, iv_b64 = encrypt_aes256_gcm(raw_bytes, aad=aad)
        bucket = self.settings.MINIO_BUCKET_NAME

        if self.settings.STORAGE_BACKEND == "postgres":
            try:
                ct_sha = compute_sha256_bytes(ciphertext)
                with db_session.SessionLocal() as db:
                    db.add(
                        EncryptedObject(
                            object_key=object_key,
                            bucket=bucket,
                            ciphertext=ciphertext,
                            byte_size=len(ciphertext),
                            ciphertext_sha256=ct_sha,
                        )
                    )
                    db.commit()
            except SQLAlchemyError as exc:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Persistent evidence database storage unavailable.",
                ) from exc
        elif self.settings.STORAGE_BACKEND == "minio":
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
            try:
                os.chmod(vault_root, 0o700)
                os.chmod(dest.parent, 0o700)
                os.chmod(dest, 0o600)
            except OSError:
                pass

        return bucket, object_key, iv_b64

    def retrieve_decrypted(self, bucket: str, object_key: str, iv_b64: str, case_id: str, evidence_code: str) -> bytes:
        aad = f"{case_id}:{evidence_code}".encode("utf-8")
        if self.settings.STORAGE_BACKEND == "postgres":
            with db_session.SessionLocal() as db:
                row = db.execute(
                    select(EncryptedObject).where(
                        EncryptedObject.object_key == object_key,
                        EncryptedObject.bucket == bucket,
                    )
                ).scalar_one_or_none()
            if row is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Encrypted evidence object not found in database storage.",
                )
            ciphertext = bytes(row.ciphertext)
        elif self.settings.STORAGE_BACKEND == "minio":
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
            if self.settings.STORAGE_BACKEND == "postgres":
                with db_session.SessionLocal() as db:
                    row = db.execute(
                        select(EncryptedObject).where(EncryptedObject.object_key == object_key)
                    ).scalar_one_or_none()
                    if row is not None:
                        db.delete(row)
                        db.commit()
            elif self.settings.STORAGE_BACKEND == "minio":
                client = self._get_minio()
                client.remove_object(bucket, object_key)
            else:
                vault_root = Path(self.settings.LOCAL_VAULT_DIR).resolve()
                target = (vault_root / bucket / object_key).resolve()
                if vault_root in target.parents and target.is_file():
                    target.unlink()
        except Exception:
            pass

    def check_health(self, db: object | None = None) -> dict[str, str | bool]:
        if self.settings.STORAGE_BACKEND == "postgres":
            try:
                if db is not None:
                    db.execute(text("SELECT 1 FROM encrypted_objects LIMIT 1"))  # type: ignore[attr-defined]
                else:
                    with db_session.SessionLocal() as s:
                        s.execute(text("SELECT 1 FROM encrypted_objects LIMIT 1"))
                return {"backend": "postgres", "healthy": True, "endpoint": "postgresql:encrypted_objects"}
            except Exception as exc:
                return {"backend": "postgres", "healthy": False, "endpoint": "postgresql:encrypted_objects", "error": type(exc).__name__}
        if self.settings.STORAGE_BACKEND == "minio":
            try:
                client = self._build_minio_client(connect_timeout=2.0, read_timeout=2.0)
                exists = client.bucket_exists(self.settings.MINIO_BUCKET_NAME)
                return {"backend": "minio", "healthy": bool(exists), "endpoint": self.settings.MINIO_ENDPOINT}
            except Exception as exc:
                return {"backend": "minio", "healthy": False, "endpoint": self.settings.MINIO_ENDPOINT, "error": type(exc).__name__}
        vault_root = Path(self.settings.LOCAL_VAULT_DIR).resolve()
        vault_root.mkdir(parents=True, exist_ok=True)
        return {"backend": "local", "healthy": vault_root.is_dir(), "endpoint": str(vault_root)}

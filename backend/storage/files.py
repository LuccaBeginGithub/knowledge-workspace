import hashlib
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

FILE_TYPES = frozenset({"pdf", "docx", "pptx", "xlsx", "md", "txt"})
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,64}")
VERSION = re.compile(r"v[1-9][0-9]{0,10}")
BLOCK_SIZE = 64 * 1024


def contained(root: Path, relative: str) -> Path:
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("Invalid storage path")
    return path


def original_path(document_id: str, version: str, extension: str) -> str:
    if not IDENTIFIER.fullmatch(document_id) or not VERSION.fullmatch(version):
        raise ValueError("Invalid document ID or file version")
    if extension not in FILE_TYPES | {"html"}:
        raise ValueError("Unsupported source format")
    return f"original/{document_id}/{version}.{extension}"


def parsed_path(document_id: str, version: str) -> str:
    original_path(document_id, version, "md")
    return f"parsed/{document_id}/{version}.md"


def stage_path(root: Path, job_id: str) -> Path:
    if not IDENTIFIER.fullmatch(job_id):
        raise ValueError("Invalid job ID")
    return contained(root, f"original/.pending/{job_id}")


def atomic_write(path: Path, blocks, limit: int, *, hash_bytes=False) -> str | None:
    digest = hashlib.sha256() if hash_bytes else None
    size = 0
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, prefix=".write-", delete=False) as file:
            temporary = Path(file.name)
            for block in blocks:
                size += len(block)
                if size > limit:
                    raise ValueError("Source exceeds the configured size limit")
                file.write(block)
                if digest is not None:
                    digest.update(block)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return digest.hexdigest() if digest is not None else None

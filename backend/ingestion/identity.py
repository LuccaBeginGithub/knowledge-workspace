import re
from urllib.parse import urlsplit, urlunsplit


def normalize_url(value: str) -> str:
    if any(character.isspace() or ord(character) < 32 for character in value) or "\\" in value:
        raise ValueError("Invalid URL")
    try:
        parts = urlsplit(value)
        host = parts.hostname
        port = parts.port
        if not host or parts.scheme not in {"http", "https"} or parts.username is not None:
            raise ValueError
        host = host.rstrip(".").encode("idna").decode("ascii").lower()
    except (ValueError, UnicodeError):
        raise ValueError("Expected an HTTP or HTTPS URL without credentials") from None
    authority = f"[{host}]" if ":" in host else host
    default = 443 if parts.scheme == "https" else 80
    if port is not None and port != default:
        authority += f":{port}"
    return urlunsplit((parts.scheme, authority, parts.path or "/", parts.query, ""))


def _basename(name: str) -> str:
    return re.sub(r"(?i)[\s._-]+v[1-9][0-9]*(?=\.[^.]+$)", "", name).casefold()


def duplicate(connection, kb_id, *, name=None, raw_hash=None, url=None, document_id=None):
    if document_id:
        return None
    if url:
        match = connection.execute(
            "SELECT document_id FROM documents WHERE kb_id=? AND canonical_url=?", (kb_id, url),
        ).fetchone()
        if match:
            return {"reason": "source_exists", "document_id": match[0]}
    if not name or not raw_hash:
        return None

    query = ("SELECT d.document_id, v.filename, v.raw_hash FROM documents d "
             "JOIN document_versions v ON v.document_id=d.document_id WHERE d.kb_id=? "
             "AND v.status IN ('ready','archived')")
    rows = connection.execute(query, (kb_id,)).fetchall()
    for reason, matches, confirm in (
        ("same_name_and_hash", lambda row: row[1] == name and row[2] == raw_hash, False),
        ("duplicate_hash", lambda row: row[2] == raw_hash, False),
        ("possible_new_version", lambda row: row[1] == name, True),
        ("possible_version_name", lambda row: row[1] and _basename(row[1]) == _basename(name), True),
    ):
        match = next((row for row in rows if matches(row)), None)
        if match:
            return {"reason": reason, "document_id": match[0], "requires_confirmation": confirm}
    return None

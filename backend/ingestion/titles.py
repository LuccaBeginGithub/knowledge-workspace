import re
from urllib.parse import unquote, urlsplit


def source_title(url, filename):
    if not url:
        return filename
    parts = urlsplit(url)
    segments = [unquote(part) for part in parts.path.split("/") if part]
    if segments and re.fullmatch(r"[a-z]{2}(?:-[a-z]{2})?", segments[0], re.I):
        segments.pop(0)
    return re.sub(r"\.html?$", "", "/".join(segments), flags=re.I) or parts.hostname


def allocate_title(db, kb_id, url, filename):
    title = source_title(url, filename)
    used = {row[0] for row in db.execute("SELECT name FROM documents WHERE kb_id=?", (kb_id,))}
    if title in used and url:
        title = f"{urlsplit(url).hostname}/{title}"
    candidate = title
    number = 2
    while candidate in used:
        candidate = f"{title} ({number})"
        number += 1
    return candidate

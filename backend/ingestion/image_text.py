"""Indexable Markdown and the character ranges it keeps from the canonical source."""
import re
from bisect import bisect_left, bisect_right
from dataclasses import dataclass

# The original spans of alt text and titles also serve as citation evidence.
_MEDIA = r"data:image/[\w.+-]+(?:;[\w.-]+=[^;,\s<>()\"']+)*"
_HEADER = _MEDIA + ";base64,"
_PAYLOAD = r"[a-z0-9+/_=-]+"
_FOLDED = _PAYLOAD + r"(?:[ \t]*\r?\n[ \t]*" + _PAYLOAD + r")*"
_URI = _MEDIA + r",[^\s()<>'\"]+"
_DATA = r"(?:" + _HEADER + _FOLDED + "|" + _URI + ")"
FIGURE = "<!-- image -->"
IMAGE_DATA = re.compile(
    r"!\[(?P<alt>(?:\\.|[^\]\\\n])*)\]\(\s*<?" + _DATA + r">?"
    r"""(?:(?P<gap>\s+)["'](?P<title>[^"'\n]*)["'])?\s*\)"""
    r"""|(?P<html><img\b(?:[^>"']|"[^"]*"|'[^']*')*>)"""
    r"|" + _HEADER + _FOLDED + r"(?=[ \t]*[)>\"'])"
    r"|" + _HEADER + _PAYLOAD + "|" + _URI + "|" + re.escape(FIGURE),
    re.IGNORECASE | re.ASCII,
)
_ALT_ATTR = re.compile(r"""\s+(?:alt|title)\s*=\s*(["'])(.*?)\1""", re.I | re.S)


def image_parts(markdown):
    for match in IMAGE_DATA.finditer(markdown):
        keep = []
        if match["html"] is not None:
            if not re.search(r"\bsrc\s*=\s*['\"]?data:image/", match["html"], re.I):
                continue
            for attr in _ALT_ATTR.finditer(markdown, match.start(), match.end()):
                if keep:
                    keep.append((attr.start(), attr.start() + 1))
                keep.append(attr.span(2))
        else:
            if match["alt"] and match["alt"].lower() != "image":
                keep.append(match.span("alt"))
            if match["title"]:
                if keep:
                    keep.append(match.span("gap"))
                keep.append(match.span("title"))
        yield match, keep


def storage_markdown(markdown):
    """Keep a small figure marker and the original caption text, without picture bytes."""
    parts = []
    cursor = 0
    for match, keep in image_parts(markdown):
        parts.extend((markdown[cursor:match.start()], FIGURE))
        parts.extend(markdown[a:b] for a, b in keep)
        cursor = match.end()
    return "".join([*parts, markdown[cursor:]]) if parts else markdown


def image_cuts(markdown):
    for match, keep in image_parts(markdown):
        cursor = match.start()
        for left, right in keep:
            if cursor < left:
                yield cursor, left
            cursor = right
        if cursor < match.end():
            yield cursor, match.end()


@dataclass
class IndexText:
    text: str
    # At each position in text, the cumulative number of omitted source characters.
    cuts: list[int]
    skipped: list[int]

    @classmethod
    def from_markdown(cls, markdown):
        chunks, cuts, skipped = [], [], []
        position = removed = 0
        for start, end in image_cuts(markdown):
            chunks.append(markdown[position:start])
            cuts.append(start - removed)
            removed += end - start
            skipped.append(removed)
            position = end
        if not cuts:
            return cls(markdown, [], [])
        chunks.append(markdown[position:])
        return cls("".join(chunks), cuts, skipped)

    def source_lines(self, original):
        """Map visible line numbers to legacy lines when an omitted URI was wrapped."""
        if not self.cuts or self.text.count("\n") == original.count("\n"):
            return None
        newlines = [m.start() for m in re.finditer("\n", original)]
        lines = []
        position = 0
        for line in self.text.splitlines(keepends=True):
            cut = bisect_right(self.cuts, position)
            source = position + (self.skipped[cut - 1] if cut else 0)
            lines.append(bisect_left(newlines, source))
            position += len(line)
        return [*lines, len(original.splitlines())]

    def source_ranges(self, start, end):
        """Map a nonempty projected interval to exact, ordered canonical slices."""
        i = bisect_right(self.cuts, start)
        ranges = []
        while start < end:
            stop = min(self.cuts[i], end) if i < len(self.cuts) else end
            shift = self.skipped[i - 1] if i else 0
            if start < stop:
                ranges.append([start + shift, stop + shift])
            start = stop
            i += 1
        return ranges


def source_intervals(metadata):
    if "source_spans" in metadata:
        return metadata["source_spans"]
    return [(metadata["start_offset"], metadata["end_offset"])] if metadata.get("start_offset") is not None else []


def canonical_passage(markdown, metadata):
    start, end = metadata.get("start_offset"), metadata.get("end_offset")
    if start is None and end is None and "source_spans" not in metadata:
        return metadata["raw_body"]
    if not (type(start) is int and type(end) is int and 0 <= start < end <= len(markdown)):
        raise ValueError("Invalid chunk source offsets.")
    spans = source_intervals(metadata)
    if not isinstance(spans, (tuple, list)) or not spans:
        raise ValueError("Invalid chunk source offsets.")
    previous = start
    for span in spans:
        if (not isinstance(span, (list, tuple)) or len(span) != 2
                or not all(type(n) is int for n in span) or not previous <= span[0] < span[1] <= end):
            raise ValueError("Invalid chunk source offsets.")
        previous = span[1]
    if spans[0][0] != start or previous != end:
        raise ValueError("Invalid chunk source offsets.")
    return "".join(markdown[left:right] for left, right in spans)

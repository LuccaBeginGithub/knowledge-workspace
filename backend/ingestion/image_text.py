"""Indexable Markdown and the character ranges it keeps from the canonical source."""
import re
from bisect import bisect_right
from dataclasses import dataclass

# Docling exports an uncaptioned picture as ![Image](data:image/...).
# For other destinations, removing only the URI preserves alt text, titles and table cells.
_MEDIA = r"data:image/[\w.+-]+(?:;[\w.-]+=[^;,\s<>()\"']+)*"
_HEADER = _MEDIA + ";base64,"
_PAYLOAD = r"[a-z0-9+/_=-]+"
_FOLDED = _PAYLOAD + r"(?:[ \t]*\r?\n[ \t]*" + _PAYLOAD + r")*"
_URI = _MEDIA + r",[^\s()<>'\"]+"
IMAGE_DATA = re.compile(
    r"!\[(?:Image)?\]\(\s*<?(?:" + _HEADER + _FOLDED + "|" + _URI + r")>?\s*\)"
    r"|" + _HEADER + _FOLDED + r"(?=[ \t]*[)>\"'])"
    r"|" + _HEADER + _PAYLOAD + "|" + _URI,
    re.IGNORECASE | re.ASCII,
)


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
        for match in IMAGE_DATA.finditer(markdown):
            chunks.append(markdown[position:match.start()])
            cuts.append(match.start() - removed)
            removed += match.end() - match.start()
            skipped.append(removed)
            position = match.end()
        if not cuts:
            return cls(markdown, [], [])
        chunks.append(markdown[position:])
        return cls("".join(chunks), cuts, skipped)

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

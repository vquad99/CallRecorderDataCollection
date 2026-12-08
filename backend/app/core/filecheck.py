"""What is inside an uploaded document, beyond its first bytes (security audit 2026-11-23, D-160).

A file that starts like a PDF, JPEG or PNG may still carry something else: HTML after a valid
image, or a PDF that runs JavaScript or starts another program when opened. Scanned consent forms
and address proofs are opened by QC and admins and delivered to the client, so they are refused
when they hold more than a picture or a document:

- PNG: the chunks must run from the signature to IEND with nothing after it.
- JPEG: the segments are followed from the start marker to the end marker; only zero padding, or
  another whole picture (a phone's second image or depth map), may follow.
- PDF: no JavaScript, no launch, form-submit or import action, no remote file or media, no
  embedded files, rich media or XFA forms, including inside compressed streams (read with a size
  limit).

The PDF is read token by token, as a reader does: the word "stream", or a dictionary's brackets,
written inside a string or a comment do not count, and a stream's data that holds the start of an
object ("12 0 obj") is refused, since a reader may open that object from the file's table while
this check skips it as data (security audit 2026-12-08, D-187).
"""

from __future__ import annotations

import re
import struct
import zlib

from app.core.errors import AppError

_REFUSED = (
    "This file holds more than a scanned page (for example a script or another file inside it), "
    "so it cannot be uploaded. Scan the page again, or save it again as a plain PDF or photo."
)
_DAMAGED = "This file is damaged or incomplete. Scan the page again."

# PDF names that make a document act when opened; /URI (a plain link) is allowed.
_ACTIVE_NAMES = frozenset(
    {
        b"/javascript",
        b"/js",
        b"/launch",
        b"/embeddedfile",
        b"/embeddedfiles",
        b"/richmedia",
        b"/xfa",
        b"/submitform",
        b"/importdata",
        b"/gotoe",
        # Opening another file, or playing media from elsewhere (a network share included):
        # D-187.
        b"/gotor",
        b"/sound",
        b"/movie",
        b"/rendition",
    }
)
# What marks a stream as an object stream (more dictionaries, compressed): its type, or /First,
# which a reader needs to read one even when the type is left out (D-187).
_OBJECT_STREAM = frozenset({b"/objstm", b"/first"})
# An object stream is read here as one zlib stream. Any other coding, a second layer or a
# predictor would hide its dictionaries from this check while a reader decodes them: refused.
_FLATE = frozenset({b"/flatedecode", b"/fl"})
_OTHER_CODING = frozenset(
    {
        b"/asciihexdecode",
        b"/ahx",
        b"/ascii85decode",
        b"/a85",
        b"/lzwdecode",
        b"/lzw",
        b"/runlengthdecode",
        b"/rl",
        b"/crypt",
        b"/decodeparms",
        b"/predictor",
    }
)
_NAME = re.compile(rb"/[A-Za-z0-9#]+")
_HEX = re.compile(rb"#([0-9A-Fa-f]{2})")
# The next thing that changes how the bytes after it are read: a comment, a string, a dictionary
# or hex string, or the word that starts a stream's data.
_TOKEN = re.compile(rb"[%(<>]|stream(?=\r?\n)")
_IN_STRING = re.compile(rb"[()\\]")
_LINE_END = re.compile(rb"[\r\n]")
_SPACE = b"\x00\t\n\x0c\r "
# The word that starts an object ("12 0 obj"): a space or line end before it (a comment between
# the numbers and the word ends with a line end too), a space or delimiter after it. Fixed
# length, so a stream of any content is searched in one pass; in compressed picture data it turns
# up by chance about once in 10 GB.
_OBJECT_START = re.compile(rb"[\x00\t\n\x0c\r ]obj(?=[\x00\t\n\x0c\r ()<>\[\]{}/%]|\Z)")
# A JPEG marker: 0xFF then a code that is not 0x00 (a stuffed byte in the picture data), 0xFF (a
# fill byte: the marker is at the last one) or a restart marker.
_JPEG_MARKER = re.compile(rb"\xff([^\x00\xff\xd0-\xd7])")
_MAX_PICTURES = 4
_MAX_SEGMENTS = 10_000
# Decompressing is bounded: a small file that expands without end is refused, not followed. A
# scan's object streams hold a few kilobytes of dictionaries; the limits leave a wide margin and
# keep one upload's check to a few seconds of work at most (D-163).
_MAX_STREAM_BYTES = 8 * 1024 * 1024
_MAX_TOTAL_BYTES = 24 * 1024 * 1024
_MAX_STREAMS = 2000
_MAX_NAMES = 200_000
_MAX_TOKENS = 500_000


def _refuse(message: str = _REFUSED) -> AppError:
    return AppError(message, code="INVALID_FILE_CONTENT", status_code=422)


def _check_png(data: bytes) -> None:
    pos = 8
    while True:
        if pos + 8 > len(data):
            raise _refuse(_DAMAGED)
        (length,) = struct.unpack(">I", data[pos : pos + 4])
        kind = data[pos + 4 : pos + 8]
        end = pos + 12 + length
        if end > len(data):
            raise _refuse(_DAMAGED)
        pos = end
        if kind == b"IEND":
            break
    if data[pos:].strip(b"\x00"):
        raise _refuse()


def _jpeg_end(data: bytes, pos: int) -> int:
    """Where the picture that starts at `pos` ends, just after its end marker, found by following
    its segments: each one's stated length is skipped (an Exif thumbnail inside is not taken for
    the end) and the picture data runs to the next marker. Stray bytes between segments are
    passed over, as a decoder does."""
    pos += 2  # the start marker
    for _ in range(_MAX_SEGMENTS):
        found = _JPEG_MARKER.search(data, pos)
        if found is None:
            raise _refuse(_DAMAGED)
        marker = found.group(1)[0]
        pos = found.end()
        if marker == 0xD9:
            return pos
        if marker == 0x01:  # TEM: no length
            continue
        if marker == 0xD8 or pos + 2 > len(data):
            raise _refuse(_DAMAGED)
        (length,) = struct.unpack(">H", data[pos : pos + 2])
        pos += length
        if length < 2 or pos > len(data):
            raise _refuse(_DAMAGED)
    raise _refuse()  # a picture has tens of segments: this file is made to keep the check busy


def _check_jpeg(data: bytes) -> None:
    """Only zero padding, or another whole picture, may follow the picture's end. Before, the last
    end marker in the file was taken for the picture's end, so a page placed between the picture
    and a final end marker passed (D-187)."""
    pos = 0
    for _ in range(_MAX_PICTURES):
        pos = _jpeg_end(data, pos)
        rest = data[pos:].lstrip(b"\x00")
        if not rest:
            return
        if not rest.startswith(b"\xff\xd8"):
            raise _refuse()
        pos = len(data) - len(rest)
    raise _refuse()


def _name(raw: bytes) -> bytes:
    """One PDF name lowercased, with #xx escapes undone (/J#61vaScript is /JavaScript)."""
    if b"#" in raw:
        raw = _HEX.sub(lambda m: bytes([int(m.group(1), 16)]), raw)
    return raw.lower()


def _names(chunk: bytes) -> set[bytes]:
    """The PDF names in a short `chunk` (one object's dictionary)."""
    return {_name(m.group(0)) for m in _NAME.finditer(chunk)}


class _Count:
    """The names and tokens read so far in one document: a scan holds a few thousand, so far more
    than that is a file made to keep the check busy (D-163)."""

    def __init__(self) -> None:
        self.names = 0
        self.tokens = 0

    def step(self) -> None:
        self.tokens += 1
        if self.tokens > _MAX_TOKENS:
            raise _refuse()


def _check_names(chunk: bytes, count: _Count) -> None:
    """Refuses `chunk` at its first active name, reading one name at a time: nothing is collected,
    so a file of millions of names costs no memory (D-163)."""
    for match in _NAME.finditer(chunk):
        count.names += 1
        if count.names > _MAX_NAMES:
            raise _refuse()
        if _name(match.group(0)) in _ACTIVE_NAMES:
            raise _refuse()


def _string_end(data: bytes, at: int, count: _Count) -> int:
    """Where the string that opens at `at` ends: brackets inside it pair up, and a backslash makes
    the next character plain. A string never closed runs to the end of the file."""
    depth = 0
    pos = at
    while (found := _IN_STRING.search(data, pos)) is not None:
        count.step()
        char = data[found.start()]
        if char == 0x5C:  # a backslash
            pos = found.start() + 2
            continue
        depth += 1 if char == 0x28 else -1
        pos = found.end()
        if depth == 0:
            return pos
    return len(data)


def _object_stream(data: bytes, dictionary: bytes, count: _Count) -> int:
    """Checks an object stream's dictionaries (`data`, still compressed); its unpacked size."""
    names = [_name(m.group(0)) for m in _NAME.finditer(dictionary)]
    if any(n in _OTHER_CODING for n in names) or sum(n in _FLATE for n in names) != 1:
        raise _refuse()
    engine = zlib.decompressobj()
    try:
        plain = engine.decompress(data, _MAX_STREAM_BYTES)
    except zlib.error:
        raise _refuse() from None  # an object stream that cannot be read is not accepted
    # Cut short (the word "endstream" placed inside the data) or larger than the limit.
    if engine.unconsumed_tail or not engine.eof:
        raise _refuse()
    _check_names(plain, count)
    return len(plain)


def _split(data: bytes, count: _Count) -> bytes:
    """The PDF without its stream bodies (the dictionaries, where actions are named). The object
    streams (more dictionaries, compressed) are decompressed within the limits and checked one by
    one as they come, then dropped (D-163). Other streams (page drawing, pictures) are skipped:
    their bytes are not names, and reading picture data as text would find "/JS" in it by chance.
    A stream starts only at the word "stream" right after a dictionary, outside any string or
    comment, and runs to the first "endstream" (D-187)."""
    outside: list[bytes] = []
    total = 0
    streams = 0
    start = 0  # where the current run of dictionaries began
    pos = 0
    depth = 0  # dictionaries open
    opened = 0  # where the outermost open dictionary began
    last = (0, -1)  # the last outermost dictionary: its start and end
    while (found := _TOKEN.search(data, pos)) is not None:
        count.step()
        at = found.start()
        char = data[at]
        if char == 0x25:  # % a comment, to the end of its line
            line_end = _LINE_END.search(data, at)
            pos = line_end.end() if line_end else len(data)
        elif char == 0x28:  # ( a string
            pos = _string_end(data, at, count)
        elif char == 0x3C:  # < a dictionary, or a hex string
            if data.startswith(b"<<", at):
                if depth == 0:
                    opened = at
                depth += 1
                pos = at + 2
            else:
                close = data.find(b">", at + 1)
                pos = close + 1 if close >= 0 else len(data)
        elif char == 0x3E:  # >
            if depth and data.startswith(b">>", at):
                depth -= 1
                if depth == 0:
                    last = (opened, at + 2)
                pos = at + 2
            else:
                pos = at + 1
        else:  # the word "stream" at the end of a line
            pos = found.end()
            if depth or last[1] < 0 or at - last[1] > 64 or data[last[1] : at].strip(_SPACE):
                continue  # not right after a dictionary (for example "endstream"): not a stream
            streams += 1
            if streams > _MAX_STREAMS:
                raise _refuse()
            body = pos + (2 if data.startswith(b"\r\n", pos) else 1)
            stop = data.find(b"endstream", body)
            if stop < 0:
                raise _refuse(_DAMAGED)
            # A reader may open an object from the file's table wherever it starts, data of
            # another stream included; this check would have skipped it.
            if _OBJECT_START.search(data, body, stop):
                raise _refuse()
            outside.append(data[start:body])
            dictionary = data[last[0] : last[1]]
            if _OBJECT_STREAM.intersection(_names(dictionary)):
                total += _object_stream(data[body:stop], dictionary, count)
                if total > _MAX_TOTAL_BYTES:
                    raise _refuse()
            start = pos = stop + len(b"endstream")
            last = (0, -1)
    outside.append(data[start:])
    return b"".join(outside)


PADDING = bytes([0, 9, 10, 12, 13, 32])  # NUL, tab, line feed, form feed, CR, space
_MARKUP = (b"<script", b"<html", b"<iframe", b"<svg", b"<!doctype html", b"<body")


def _check_pdf(data: bytes) -> None:
    # Every complete PDF ends with %%EOF; whitespace or zero padding may follow.
    if b"%%EOF" not in data.rstrip(PADDING)[-2048:]:
        raise _refuse(_DAMAGED)
    count = _Count()
    outside = _split(data, count)
    if any(tag in outside.lower() for tag in _MARKUP):
        raise _refuse()
    _check_names(outside, count)


def check_document(data: bytes, content_type: str) -> None:
    """422 INVALID_FILE_CONTENT when a document carries more than its picture or pages."""
    if content_type == "image/png":
        _check_png(data)
    elif content_type == "image/jpeg":
        _check_jpeg(data)
    elif content_type == "application/pdf":
        _check_pdf(data)

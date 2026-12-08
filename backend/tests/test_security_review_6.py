"""Fixes from the security audit of 2026-12-08 (D-187) to the check of what is inside an uploaded
document (core/filecheck.py); it needs no database.

Requirements: SEC-006, SEC-011, PART-016

The PDF check found a stream's dictionary by looking back for "obj" and its end at the first
"endstream", and knew an object stream by its type only; a JPEG ended at its last end marker.
Each test below builds the file a reviewer showed passing, and an ordinary file of the same kind.
The other fixes of the audit are tested beside their areas: a moderator moved to another role
and a UPI ID holding a phone number (test_participant_payment.py), an address proof on file
(test_participant_documents.py), a recording or a call started while its task is taken back
(test_recordings.py, test_telephony.py).
"""

from __future__ import annotations

import struct
import time
import zlib

from tests.test_security_review_4 import CATALOG, _pdf, _refused

PDF = "application/pdf"
JPEG = "image/jpeg"
SCRIPT = b"<< /S /JavaScript /JS (app.alert(1)) >>"


def _stream(number: int, dictionary: bytes, data: bytes) -> bytes:
    return (
        b"%d 0 obj\n<< " % number
        + dictionary
        + b" /Length %d >>\nstream\n" % len(data)
        + data
        + b"\nendstream\nendobj\n"
    )


def _object_stream(dictionary: bytes, objects: bytes, compress: bool = True) -> bytes:
    data = zlib.compress(objects) if compress else objects
    return _stream(8, dictionary, data)


def test_an_object_stream_is_read_however_its_dictionary_is_written() -> None:
    """Before: a key or a string holding "obj" after the type (/Xobj, (obj)), or no type at all,
    and the stream was not read; a second layer of compression hid it as well."""
    inside = b"7 0 " + SCRIPT
    flate = b"/N 1 /First 4 /Filter /FlateDecode"
    for dictionary in (
        b"/Type /ObjStm " + flate,
        b"/Type /ObjStm /Xobj 1 " + flate,
        b"/Type /ObjStm /Note (obj) " + flate,
        flate,  # a reader needs only /N and /First
    ):
        assert _refused(_pdf(CATALOG + _object_stream(dictionary, inside)), PDF), dictionary
    twice = _stream(
        8,
        b"/Type /ObjStm /N 1 /First 4 /Filter [/FlateDecode /FlateDecode]",
        zlib.compress(zlib.compress(inside)),
    )
    assert _refused(_pdf(CATALOG + twice), PDF)
    predicted = b"/Type /ObjStm " + flate + b" /DecodeParms << /Predictor 12 /Columns 5 >>"
    assert _refused(_pdf(CATALOG + _object_stream(predicted, inside)), PDF)
    # An ordinary object stream passes.
    plain = _object_stream(b"/Type /ObjStm " + flate, b"7 0 << /Type /Font >>")
    assert not _refused(_pdf(CATALOG + plain), PDF)


def test_an_object_stream_cut_short_by_the_word_endstream_is_refused() -> None:
    """Before: "endstream" written inside the compressed data (a stored block) ended the stream
    there for this check, and what followed was never unpacked."""
    first, second = b"7 0 %endstream\n", SCRIPT
    stored = b"\x00" + struct.pack("<HH", len(first), 0xFFFF ^ len(first)) + first
    rest = zlib.compressobj(9, zlib.DEFLATED, -15)
    tail = rest.compress(second) + rest.flush()
    data = b"\x78\x9c" + stored + tail + struct.pack(">I", zlib.adler32(first + second))
    assert zlib.decompress(data) == first + second
    assert b"endstream" in data
    stream = _stream(8, b"/Type /ObjStm /N 1 /First 4 /Filter /FlateDecode", data)
    assert _refused(_pdf(CATALOG + stream), PDF)


def test_stream_words_in_strings_and_objects_in_stream_data_hide_nothing() -> None:
    """Before: "stream" inside a string started a stream for this check, and everything up to the
    next "endstream" was skipped; an object placed inside a stream's data, which a reader opens
    from the file's table, was skipped as data; so was the rest of a file whose stream never
    ended."""
    picture = _stream(6, b"/Subtype /Image", b"abc")
    in_string = b"5 0 obj\n<< /Note (a >>\nstream\n) /S /JavaScript /JS (x) >>\nendobj\n"
    assert _refused(_pdf(CATALOG + in_string + picture), PDF)
    in_data = _stream(6, b"/Subtype /Image", b"abc\n7 0 obj\n" + SCRIPT + b"\nendobj")
    assert _refused(_pdf(CATALOG + in_data), PDF)
    commented = _stream(6, b"/Subtype /Image", b"abc\n7 0 % hidden\nobj " + SCRIPT)
    assert _refused(_pdf(CATALOG + commented), PDF)
    unended = b"6 0 obj\n<< /Length 3 >>\nstream\nabc\n7 0 obj\n" + SCRIPT + b"\nendobj\n"
    assert _refused(_pdf(CATALOG + unended), PDF)
    # The word in a comment or a string, and picture data, are no trouble in an ordinary file.
    words = b"% a picture stream\n5 0 obj\n<< /Title (endstream stream obj) >>\nendobj\n"
    drawing = _stream(9, b"", b"BT /F1 12 Tf 72 712 Td (Consent form) Tj ET")
    assert not _refused(_pdf(CATALOG + words + picture + drawing), PDF)


def test_opening_another_file_or_media_is_refused() -> None:
    for action in (
        b"<< /S /GoToR /F (\\\\\\\\203.0.113.5\\\\s\\\\x.pdf) /D [0 /Fit] >>",
        b"<< /S /Sound /Sound 9 0 R >>",
        b"<< /S /Movie /T (clip) >>",
        b"<< /S /Rendition /OP 0 >>",
    ):
        opened = b"1 0 obj\n<< /Type /Catalog /OpenAction " + action + b" >>\nendobj\n"
        assert _refused(_pdf(opened), PDF), action
    link = b"4 0 obj\n<< /Type /Action /S /URI /URI (https://example.org) >>\nendobj\n"
    assert not _refused(_pdf(CATALOG + link), PDF)  # a plain link is still allowed


def _jpeg(scan: bytes = b"\x11\x22\x33" * 40) -> bytes:
    """A picture in outline, as a camera writes one: the start marker, a JFIF header, an Exif
    block whose thumbnail has its own end marker, the scan header, the picture data and the end
    marker."""
    thumbnail = b"\xff\xd8" + b"\x22" * 20 + b"\xff\xd9"
    exif = b"Exif\x00\x00" + thumbnail
    jfif = b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    return (
        b"\xff\xd8"
        + b"\xff\xe0"
        + struct.pack(">H", 2 + len(jfif))
        + jfif
        + b"\xff\xe1"
        + struct.pack(">H", 2 + len(exif))
        + exif
        + b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00"
        + scan
        + b"\xff\xd9"
    )


def test_a_jpeg_ends_where_its_segments_end() -> None:
    """Before: the last end marker in the file was taken for the picture's end, so a page put
    between the picture and a final end marker passed."""
    page = b"<html><script>alert(1)</script></html>"
    assert _refused(_jpeg() + page + b"\xff\xd9", JPEG)
    assert _refused(_jpeg() + b"PK\x03\x04" + b"A" * 100 + b"\xff\xd9", JPEG)
    assert _refused(_jpeg() + page, JPEG)
    assert _refused(_jpeg()[:-2], JPEG)  # never ends
    assert _refused(_jpeg() * 5, JPEG)  # more pictures than a phone puts in one file
    # Ordinary pictures pass: stuffed bytes and restart markers in the data, zero padding, a
    # second picture after the first (a phone's depth map or second image).
    assert not _refused(_jpeg(b"\x11\xff\x00\x22\xff\xd3\x33" * 30), JPEG)
    assert not _refused(_jpeg() + b"\x00" * 16, JPEG)
    assert not _refused(_jpeg() + _jpeg(), JPEG)


def test_files_made_to_keep_the_check_busy_are_dealt_with_quickly() -> None:
    """The new reading must stay a single pass however a file is made (D-163's limits)."""
    size = 9 * 1024 * 1024
    for data, kind in (
        (b"%PDF-1.4\n" + b"(" * size + b"\n%%EOF\n", PDF),
        (b"%PDF-1.4\n" + b"<" * size + b"\n%%EOF\n", PDF),
        (
            b"%PDF-1.4\n<< /Length 1 >>\nstream\n"
            + b"1 0 %x\n" * (size // 8)
            + b"endstream\n%%EOF",
            PDF,
        ),
        (b"\xff\xd8" + b"\xff\xfe\x00\x02" * (size // 4) + b"\xff\xd9", JPEG),
        (b"\xff\xd8" + b"\xff" * size + b"\xff\xd9", JPEG),
    ):
        started = time.perf_counter()
        _refused(data, kind)
        assert time.perf_counter() - started < 5, data[:40]

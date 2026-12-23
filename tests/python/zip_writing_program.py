"""Create and append to ZIP archives; every line must agree with CPython."""
import io
import os
import stat
import sys
import tempfile
import warnings
import zipfile

os.environ["SOURCE_DATE_EPOCH"] = "1700000000"


def show(label, archive):
    print(label, repr(archive.comment), archive.namelist())
    for info in archive.infolist():
        print("  ", info.filename, info.date_time, info.compress_type, info.CRC, info.file_size,
              hex(info.external_attr), info.create_system, info.create_version, info.extract_version,
              info.header_offset, len(info.extra), info.comment, info.is_dir())
        if info.compress_type == zipfile.ZIP_STORED:
            print("  ", info)
    print("  ", archive.testzip())


def attempt(label, action):
    try:
        print(label, action())
    except Exception as error:
        print(label, type(error).__name__, error)


# Stored members: the archive is the same byte for byte.
target = io.BytesIO()
with zipfile.ZipFile(target, "w") as archive:
    print(archive.mode, archive.compression, archive.filename)
    archive.writestr("a.txt", "text \u00e9")
    with archive.open("b/c.bin", "w", force_zip64=True) as member:
        print(member.name, member.mode, member.writable(), member.readable(), member.seekable(), member.closed)
        print(member.write(b"one"), member.write(bytearray(b"two")), member.write(memoryview(b"three")))
    print(member.closed)
    attempt("closed member", lambda: member.write(b"x"))
    archive.mkdir("folder")
    archive.mkdir("caf\u00e9", 0o700)
    archive.mkdir("\u4e2d")
    archive.writestr("caf\u00e9.txt", b"")
    info = zipfile.ZipInfo("own", (1999, 12, 31, 23, 59, 58))
    info.comment = b"note"
    info.extra = b"\x99\x99\x02\x00ab"
    info.external_attr = 0o644 << 16
    archive.writestr(info, b"own data")
    archive.comment = b"the end"
    print(archive.read("a.txt"), archive.read("own"), archive.open("b/c.bin").read())
print(len(target.getvalue()), target.getvalue().hex())
with zipfile.ZipFile(io.BytesIO(target.getvalue())) as archive:
    show("stored", archive)

# Compressed members.
text = b"".join(b"line %d of the text\n" % (i % 50) for i in range(4000))
target = io.BytesIO()
with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
    archive.writestr("deflated", text)
    archive.writestr("fast", text, compresslevel=1)
    archive.writestr("bzip2", text, zipfile.ZIP_BZIP2)
    archive.writestr("plain", text, compress_type=zipfile.ZIP_STORED)
    with archive.open("pieces", "w") as member:
        for start in range(0, len(text), 1000):
            member.write(text[start:start + 1000])
with zipfile.ZipFile(target) as archive:
    for info in archive.infolist():
        print(info.filename, info.compress_type, info.extract_version, info.file_size, info.CRC,
              info.compress_size <= info.file_size, archive.read(info) == text)

with tempfile.TemporaryDirectory() as folder:
    path = os.path.join(folder, "made.zip")
    source = os.path.join(folder, "source.txt")
    with open(source, "wb") as stream:
        stream.write(text)
    os.chmod(source, 0o640)
    os.utime(source, (1600000000, 1600000000))
    with zipfile.ZipFile(path, "x") as archive:
        print(os.path.basename(archive.filename), repr(archive).replace(folder, "<folder>"))
        archive.write(source, "inner/source.txt")
        archive.write(source, "deflated.txt", zipfile.ZIP_DEFLATED, 9)
        archive.write(folder, "whole")
        archive.getinfo("whole/").external_attr &= 0xFFFF
    print(repr(archive))
    try:
        zipfile.ZipFile(path, "x")
    except FileExistsError:
        print("exists")
    with zipfile.ZipFile(path, "a") as archive:
        archive.writestr("added", "later")
        print(archive.read("inner/source.txt") == text)
    with zipfile.ZipFile(path, "a") as archive:
        pass
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            print(info.filename, info.file_size, info.CRC, stat.filemode(info.external_attr >> 16), info.date_time[0])
        attempt("read only", lambda: archive.writestr("x", b""))
        archive.extractall(os.path.join(folder, "out"))
    with open(os.path.join(folder, "out", "inner", "source.txt"), "rb") as stream:
        print(stream.read() == text)
    # Appending to a file that is no archive keeps its contents.
    with zipfile.ZipFile(source, "a") as archive:
        archive.writestr("tail", "tail")
    with open(source, "rb") as stream:
        print(stream.read(len(text)) == text, stream.read(2))
    # The same archive with other data in front, whose offsets do not count it.
    with open(path, "rb") as stream:
        shifted = io.BytesIO(b"#!/bin/sh\n" + stream.read())
    with zipfile.ZipFile(shifted) as archive:
        print(archive.start_dir, archive.getinfo("added").header_offset, archive.read("added"))
    with zipfile.ZipFile(os.path.join(folder, "new.zip"), "a") as archive:
        archive.writestr("first", "1")
    print(zipfile.is_zipfile(os.path.join(folder, "new.zip")), zipfile.is_zipfile(__file__))


class Pipe:
    """A stream that can neither tell nor seek."""

    def __init__(self):
        self.pieces = []

    def write(self, data):
        self.pieces.append(bytes(data))
        return len(data)

    def flush(self):
        pass


pipe = Pipe()
with zipfile.ZipFile(pipe, "w") as archive:
    archive.writestr("streamed", b"0123456789")
    with archive.open("large", "w", force_zip64=True) as member:
        member.write(b"abc")
print(b"".join(pipe.pieces).hex())
with zipfile.ZipFile(io.BytesIO(b"".join(pipe.pieces))) as archive:
    print(archive.read("streamed"), archive.read("large"), archive.getinfo("large").flag_bits)

archive = zipfile.ZipFile(io.BytesIO(), "w")
member = archive.open("open", "w")
attempt("second writer", lambda: archive.open("other", "w"))
attempt("read while writing", lambda: archive.read("open"))
attempt("close while writing", archive.close)
attempt("text", lambda: member.write("text"))
member.close()
attempt("mode", lambda: archive.open("open", "rb"))
attempt("directory", lambda: archive.mkdir(zipfile.ZipInfo("file")))
attempt("directory", lambda: archive.mkdir(5))
attempt("comment", lambda: setattr(archive, "comment", "text"))
with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    archive.writestr("open", b"again")
print([str(w.message) for w in caught], archive.namelist(), archive.read("open"))
archive.close()
archive.close()
attempt("closed", lambda: archive.writestr("x", b""))
attempt("closed", lambda: archive.read("open"))
attempt("archive mode", lambda: zipfile.ZipFile(io.BytesIO(), "q"))
attempt("compression", lambda: zipfile.ZipFile(io.BytesIO(), "w", 77))
attempt("early date", lambda: zipfile.ZipInfo("x", (1979, 1, 1, 0, 0, 0)))
attempt("no zip64", lambda: zipfile.ZipFile(io.BytesIO(), "w", allowZip64=False).open("x", "w", force_zip64=True))
print(zipfile.ZipInfo("cut\0off").filename, zipfile.ZipInfo("plain"), zipfile.ZipInfo("dir/"))

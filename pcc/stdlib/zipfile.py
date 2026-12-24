"""ZIP archives for pcc programs.

The parser reads classic single-disk ZIP archives with stored, DEFLATE or bzip2
members, verifies their CRC and bounds the size of what it extracts.
Extraction rejects lexical traversal and resolvable pre-existing symlink
escapes; it is not a race-free filesystem sandbox.  Archives are created and
appended to with the records CPython's zipfile writes.  Archives that need
ZIP64 records, encryption and LZMA members raise an exception.  Threads that
share a ZipFile must take turns.
"""
from __future__ import annotations

import builtins
import bz2
import io
import os
import stat
import time
import zlib


ZIP_STORED = 0
ZIP_DEFLATED = 8
ZIP_BZIP2 = 12
ZIP_LZMA = 14

ZIP64_LIMIT = (1 << 31) - 1
ZIP_FILECOUNT_LIMIT = (1 << 16) - 1

_METHOD_NAMES = {ZIP_STORED: "store", ZIP_DEFLATED: "deflate", ZIP_BZIP2: "bzip2", ZIP_LZMA: "lzma"}
_DATA_DESCRIPTOR = 0x8
_UTF8_NAME = 0x800
# The characters of code page 437 above ASCII.
_CP437 = (
    "\xc7\xfc\xe9\xe2\xe4\xe0\xe5\xe7\xea\xeb\xe8\xef\xee\xec\xc4\xc5"
    "\xc9\xe6\xc6\xf4\xf6\xf2\xfb\xf9\xff\xd6\xdc\xa2\xa3\xa5\u20a7\u0192"
    "\xe1\xed\xf3\xfa\xf1\xd1\xaa\xba\xbf\u2310\xac\xbd\xbc\xa1\xab\xbb"
    "\u2591\u2592\u2593\u2502\u2524\u2561\u2562\u2556\u2555\u2563\u2551\u2557\u255d\u255c\u255b\u2510"
    "\u2514\u2534\u252c\u251c\u2500\u253c\u255e\u255f\u255a\u2554\u2569\u2566\u2560\u2550\u256c\u2567"
    "\u2568\u2564\u2565\u2559\u2558\u2552\u2553\u256b\u256a\u2518\u250c\u2588\u2584\u258c\u2590\u2580"
    "\u03b1\xdf\u0393\u03c0\u03a3\u03c3\xb5\u03c4\u03a6\u0398\u03a9\u03b4\u221e\u03c6\u03b5\u2229"
    "\u2261\xb1\u2265\u2264\u2320\u2321\xf7\u2248\xb0\u2219\xb7\u221a\u207f\xb2\u25a0\xa0"
)

_MAX_ARCHIVE = 128 * 1024 * 1024
_MAX_MEMBER = 64 * 1024 * 1024
_MAX_ENTRIES = 100000


class BadZipFile(Exception):
    pass


BadZipfile = BadZipFile


class LargeZipFile(Exception):
    pass


def _u16(data, offset):
    return int.from_bytes(data[offset:offset + 2], "little")


def _u32(data, offset):
    return int.from_bytes(data[offset:offset + 4], "little")


def _little(value, size):
    return value.to_bytes(size, "little")


def _decode_cp437(raw):
    pieces = []
    for value in raw:
        pieces.append(chr(value) if value < 128 else _CP437[value - 128])
    return "".join(pieces)


def _encode_name(name, flag_bits):
    """The stored name and the flags that go with it. UTF-8 is used when the
    flag asks for it or the name has a character outside code page 437."""
    if flag_bits & _UTF8_NAME:
        return name.encode("utf-8"), flag_bits
    raw = bytearray()
    for char in name:
        code = ord(char)
        if code > 127:
            code = _CP437.find(char)
            if code < 0:
                return name.encode("utf-8"), flag_bits | _UTF8_NAME
            code += 128
        raw.append(code)
    return bytes(raw), flag_bits


def _check_compression(compression):
    if compression == ZIP_LZMA:
        raise NotImplementedError("LZMA ZIP members are not runtime-owned")
    if compression not in (ZIP_STORED, ZIP_DEFLATED, ZIP_BZIP2):
        raise NotImplementedError("That compression method is not supported")


def _dos_date(date_time):
    return (date_time[0] - 1980) << 9 | date_time[1] << 5 | date_time[2]


def _dos_time(date_time):
    return date_time[3] << 11 | date_time[4] << 5 | (date_time[5] // 2)


def _decode_name(raw, flag_bits):
    if flag_bits & _UTF8_NAME:
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            raise BadZipFile("invalid UTF-8 ZIP member name")
    return _decode_cp437(raw)


def _read_source(file):
    """The whole archive from the start of ``file``, which need not be there."""
    file.seek(0)
    payload = file.read(_MAX_ARCHIVE + 1)
    if len(payload) > _MAX_ARCHIVE:
        raise LargeZipFile("ZIP archive exceeds the 128 MiB read limit")
    return bytes(payload)


def _find_eocd(data):
    minimum = len(data) - 65557
    if minimum < 0:
        minimum = 0
    offset = len(data) - 22
    while offset >= minimum:
        if data[offset:offset + 4] == b"PK\x05\x06":
            comment_size = _u16(data, offset + 20)
            if offset + 22 + comment_size == len(data):
                return offset
        offset -= 1
    raise BadZipFile("File is not a zip file")


def _safe_target(root, member_name):
    if "\x00" in member_name:
        raise BadZipFile("ZIP member contains a NUL byte")
    normalized = member_name.replace("\\", "/")
    # On Windows os.path.join() drops the destination for a name with a drive,
    # such as "C:member".
    if normalized.startswith("/") or os.path.splitdrive(member_name)[0]:
        raise BadZipFile("absolute ZIP member path is not safe to extract")
    pieces = []
    for piece in normalized.split("/"):
        if piece == "" or piece == ".":
            continue
        if piece == "..":
            raise BadZipFile("parent traversal in ZIP member path")
        pieces.append(piece)
    target = str(root)
    for piece in pieces:
        target = os.path.join(target, piece)
    resolved_root = os.path.realpath(str(root))
    # Only Windows treats both spellings as path separators. Normalize the
    # containment comparison, not the paths used for filesystem operations.
    windows_separators = os.sep == "\\"
    comparison_root = resolved_root.replace("\\", "/") if windows_separators else resolved_root
    root_prefix = comparison_root
    if not root_prefix.endswith("/"):
        root_prefix = root_prefix + "/"
    # The pcc runtime's realpath helper deliberately falls back to lexical
    # normalization when the final path doesn't exist.  Resolve each existing
    # prefix separately so a symlinked parent can't disappear in that fallback.
    lexical_prefix = str(root)
    resolved_prefix = resolved_root
    for piece in pieces:
        lexical_prefix = os.path.join(lexical_prefix, piece)
        if os.path.exists(lexical_prefix):
            resolved_prefix = os.path.realpath(lexical_prefix)
        elif os.path.lexists(lexical_prefix):
            # Opening a broken link for writing creates its target, which may
            # be anywhere; the lexical path below would not show that.
            raise BadZipFile("ZIP member path is a broken symbolic link")
        else:
            resolved_prefix = os.path.join(resolved_prefix, piece)
        comparison_prefix = resolved_prefix.replace("\\", "/") if windows_separators else resolved_prefix
        if (
            comparison_prefix != comparison_root
            and not comparison_prefix.startswith(root_prefix)
        ):
            raise BadZipFile("ZIP member resolves outside the extraction root")
    return target


class ZipInfo:
    def __init__(self, filename="NoName", date_time=(1980, 1, 1, 0, 0, 0)):
        self.orig_filename = filename
        end = filename.find("\0")
        if end >= 0:
            filename = filename[:end]
        if os.sep != "/":
            filename = filename.replace(os.sep, "/")
        self.filename = filename
        self.date_time = date_time
        if date_time[0] < 1980:
            raise ValueError("ZIP does not support timestamps before 1980")
        self.compress_type = ZIP_STORED
        self.compress_level = None
        self.comment = b""
        self.extra = b""
        self.create_system = 0 if os.name == "nt" else 3
        self.create_version = 20
        self.extract_version = 20
        self.reserved = 0
        self.flag_bits = 0
        self.volume = 0
        self.internal_attr = 0
        self.external_attr = 0
        self.header_offset = 0
        self.CRC = 0
        self.compress_size = 0
        self.file_size = 0
        self._raw_filename = b""

    @classmethod
    def from_file(cls, filename, arcname=None, *, strict_timestamps=True):
        filename = os.fspath(filename)
        status = os.stat(filename)
        is_directory = stat.S_ISDIR(status.st_mode)
        date_time = tuple(time.localtime(status.st_mtime)[0:6])
        if not strict_timestamps and date_time[0] < 1980:
            date_time = (1980, 1, 1, 0, 0, 0)
        elif not strict_timestamps and date_time[0] > 2107:
            date_time = (2107, 12, 31, 23, 59, 59)
        if arcname is None:
            arcname = filename
        arcname = os.path.normpath(os.path.splitdrive(arcname)[1])
        while arcname[0] in (os.sep, os.altsep):
            arcname = arcname[1:]
        if is_directory:
            arcname += "/"
        info = cls(arcname, date_time)
        info.external_attr = (status.st_mode & 0xFFFF) << 16
        if is_directory:
            info.external_attr |= 0x10  # the MS-DOS directory flag
        else:
            info.file_size = status.st_size
        return info

    def is_dir(self):
        return self.filename.endswith("/")

    def _header(self, signature, made_by, zip64):
        """What the local header and the central entry have in common: the fixed
        fields, then the name with the extra data."""
        sizes = [self.CRC, self.compress_size, self.file_size]
        if signature == b"PK\x03\x04" and self.flag_bits & _DATA_DESCRIPTOR:
            sizes = [0, 0, 0]  # They follow the data.
        extra = self.extra
        if zip64:
            extra = (extra + _little(1, 2) + _little(16, 2)
                     + _little(sizes[2], 8) + _little(sizes[1], 8))
            sizes[1] = sizes[2] = 0xFFFFFFFF
        version = 46 if self.compress_type == ZIP_BZIP2 else 45 if zip64 else 20
        self.extract_version = max(version, self.extract_version)
        self.create_version = max(version, self.create_version)
        name, flags = _encode_name(self.filename, self.flag_bits)
        self._raw_filename = name
        fixed = (signature + made_by
                 + bytes([self.extract_version, self.reserved])
                 + _little(flags, 2) + _little(self.compress_type, 2)
                 + _little(_dos_time(self.date_time), 2)
                 + _little(_dos_date(self.date_time), 2)
                 + _little(sizes[0], 4) + _little(sizes[1], 4)
                 + _little(sizes[2], 4) + _little(len(name), 2)
                 + _little(len(extra), 2))
        return fixed, name + extra

    def FileHeader(self, zip64=None):
        if zip64 is None:
            zip64 = self.file_size > ZIP64_LIMIT or self.compress_size > ZIP64_LIMIT
        fixed, tail = self._header(b"PK\x03\x04", b"", zip64)
        return fixed + tail

    def _central_entry(self):
        made_by = bytes([self.create_version, self.create_system])
        fixed, tail = self._header(b"PK\x01\x02", made_by, False)
        return (fixed + _little(len(self.comment), 2)
                + _little(0, 2) + _little(self.internal_attr, 2)
                + _little(self.external_attr, 4)
                + _little(self.header_offset, 4) + tail + self.comment)

    def __repr__(self):
        result = "<" + type(self).__name__ + " filename=" + repr(self.filename)
        if self.compress_type != ZIP_STORED:
            result += " compress_type=" + _METHOD_NAMES.get(self.compress_type, str(self.compress_type))
        mode = self.external_attr >> 16
        attributes = self.external_attr & 0xFFFF
        if mode:
            result += " filemode=" + repr(stat.filemode(mode))
        if attributes:
            result += " external_attr=" + hex(attributes)
        is_directory = self.is_dir()
        if not is_directory or self.file_size:
            result += " file_size=" + str(self.file_size)
        if ((not is_directory or self.compress_size)
                and (self.compress_type != ZIP_STORED or self.file_size != self.compress_size)):
            result += " compress_size=" + str(self.compress_size)
        return result + ">"


class _Tellable:
    """An output stream that counts what it is given, for one without tell."""

    def __init__(self, stream):
        self._stream = stream
        self._offset = 0

    def write(self, data):
        count = self._stream.write(data)
        self._offset += count
        return count

    def tell(self):
        return self._offset

    def flush(self):
        self._stream.flush()

    def close(self):
        self._stream.close()


class _ZipWriteFile(io.BufferedIOBase):
    """The stream ``ZipFile.open(name, "w")`` returns."""

    def __init__(self, archive, info, zip64):
        self._archive = archive
        self._info = info
        self._zip64 = zip64
        self._closed = False
        self._compressor = None
        level = info.compress_level
        if info.compress_type == ZIP_DEFLATED:
            self._compressor = zlib.compressobj(
                zlib.Z_DEFAULT_COMPRESSION if level is None else level,
                zlib.DEFLATED, -zlib.MAX_WBITS)
        elif info.compress_type == ZIP_BZIP2:
            self._compressor = bz2.BZ2Compressor(9 if level is None else level)
        self._file_size = 0
        self._compress_size = 0
        self._crc = 0

    @property
    def name(self):
        return self._info.filename

    @property
    def mode(self):
        return "wb"

    @property
    def closed(self):
        return self._closed

    def readable(self):
        return False

    def seekable(self):
        return False

    def writable(self):
        return True

    def flush(self):
        if self._closed:
            raise ValueError("I/O operation on closed file.")

    def _store(self, data):
        self._compress_size += len(data)
        self._archive.fp.write(data)

    def write(self, data):
        if self._closed:
            raise ValueError("I/O operation on closed file.")
        if not isinstance(data, (bytes, bytearray)):
            data = bytes(memoryview(data))
        count = len(data)
        self._file_size += count
        self._crc = zlib.crc32(data, self._crc)
        self._store(data if self._compressor is None else self._compressor.compress(data))
        return count

    def close(self):
        if self._closed:
            return
        self._closed = True
        archive = self._archive
        info = self._info
        try:
            if self._compressor is not None:
                self._store(self._compressor.flush())
            info.compress_size = self._compress_size
            info.CRC = self._crc
            info.file_size = self._file_size
            if not self._zip64:
                if self._file_size > ZIP64_LIMIT:
                    raise RuntimeError("File size too large, try using force_zip64")
                if self._compress_size > ZIP64_LIMIT:
                    raise RuntimeError("Compressed size too large, try using force_zip64")
            if info.flag_bits & _DATA_DESCRIPTOR:
                width = 8 if self._zip64 else 4
                archive.fp.write(b"PK\x07\x08" + _little(info.CRC, 4)
                                 + _little(info.compress_size, width)
                                 + _little(info.file_size, width))
                archive.start_dir = archive.fp.tell()
            else:
                archive.start_dir = archive.fp.tell()
                archive.fp.seek(info.header_offset)
                archive.fp.write(info.FileHeader(self._zip64))
                archive.fp.seek(archive.start_dir)
            archive.filelist.append(info)
            archive.NameToInfo[info.filename] = info
        finally:
            archive._writing = False

    def __enter__(self):
        if self._closed:
            raise ValueError("I/O operation on closed file.")
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()


class ZipFile:
    fp = None  # __del__ reads it after a failed __init__

    def __init__(
        self,
        file,
        mode="r",
        compression=ZIP_STORED,
        allowZip64=True,
        compresslevel=None,
        *,
        strict_timestamps=True,
        metadata_encoding=None,
    ):
        if mode not in ("r", "w", "x", "a"):
            raise ValueError("ZipFile requires mode 'r', 'w', 'x', or 'a'")
        _check_compression(compression)
        if metadata_encoding is not None:
            if mode != "r":
                raise ValueError("metadata_encoding is only supported for reading files")
            raise NotImplementedError(
                "custom ZIP metadata encodings are not runtime-owned"
            )
        self.mode = mode
        self.compression = compression
        self.compresslevel = compresslevel
        self.filelist = []
        self.NameToInfo = {}
        self.start_dir = 0
        self._allowZip64 = allowZip64
        self._strict_timestamps = strict_timestamps
        self._comment = b""
        self._data = b""
        self._modified = False
        self._writing = False
        self._seekable = True
        if hasattr(file, "read") or hasattr(file, "write"):
            self._file_passed = True
            self.filename = getattr(file, "name", None)
            self.fp = file
        else:
            self._file_passed = False
            self.filename = os.fspath(file)
            self.fp = self._open_path(self.filename, mode)
        try:
            if mode == "r":
                self._data = _read_source(self.fp)
                self._parse()
            elif mode == "a":
                self._start_append()
            else:
                self._modified = True
                self._start_write()
        except BaseException:
            self._close_file()
            raise

    @staticmethod
    def _open_path(path, mode):
        attempts = {"r": ["rb"], "w": ["w+b", "wb"], "x": ["x+b", "xb"],
                    "a": ["r+b", "w+b", "wb"]}[mode]
        for file_mode in attempts[:-1]:
            try:
                return builtins.open(path, file_mode)
            except OSError:
                pass
        return builtins.open(path, attempts[-1])

    def _close_file(self):
        stream = self.fp
        self.fp = None
        if not self._file_passed:
            stream.close()

    def _start_write(self):
        try:
            self.start_dir = self.fp.tell()
        except (AttributeError, OSError):
            self.fp = _Tellable(self.fp)
            self._seekable = False
            return
        try:
            self.fp.seek(self.start_dir)
        except (AttributeError, OSError):
            self._seekable = False

    def _start_append(self):
        self._data = _read_source(self.fp)
        try:
            self._parse()
            self.fp.seek(self.start_dir)
        except BadZipFile:
            # Not an archive: one is added after what is there.
            self.filelist = []
            self.NameToInfo = {}
            self.fp.seek(0, 2)
            self._modified = True
            self.start_dir = self.fp.tell()

    @property
    def comment(self):
        return self._comment

    @comment.setter
    def comment(self, comment):
        if not isinstance(comment, bytes):
            raise TypeError("comment: expected bytes, got " + type(comment).__name__)
        self._comment = comment[:0xFFFF]
        self._modified = True

    def __repr__(self):
        result = "<" + type(self).__module__ + "." + type(self).__qualname__
        if self.fp is None:
            return result + " [closed]>"
        if self._file_passed:
            result += " file=" + repr(self.fp)
        elif self.filename is not None:
            result += " filename=" + repr(self.filename)
        return result + " mode=" + repr(self.mode) + ">"

    def _parse(self):
        data = self._data
        eocd = _find_eocd(data)
        disk_number = _u16(data, eocd + 4)
        central_disk = _u16(data, eocd + 6)
        disk_entries = _u16(data, eocd + 8)
        total_entries = _u16(data, eocd + 10)
        central_size = _u32(data, eocd + 12)
        central_offset = _u32(data, eocd + 16)
        self._comment = data[eocd + 22:]
        if disk_number != 0 or central_disk != 0 or disk_entries != total_entries:
            raise BadZipFile("multi-disk ZIP archives are not supported")
        # A ZIP64 locator before this record moves the central directory, even
        # when every value here still fits.
        if (
            (eocd >= 20 and data[eocd - 20:eocd - 16] == b"PK\x06\x07")
            or total_entries == 0xFFFF
            or central_size == 0xFFFFFFFF
            or central_offset == 0xFFFFFFFF
        ):
            raise LargeZipFile("ZIP64 archives are not runtime-owned")
        if total_entries > _MAX_ENTRIES:
            raise BadZipFile("ZIP archive has too many members")
        # Offsets count from the start of the archive, which other data, such
        # as the stub of a self-extracting archive, can precede.
        prefix = eocd - central_size - central_offset
        if prefix < 0:
            raise BadZipFile("central directory extends beyond its boundary")
        self.start_dir = prefix + central_offset

        offset = self.start_dir
        count = 0
        while count < total_entries:
            if offset + 46 > len(data) or data[offset:offset + 4] != b"PK\x01\x02":
                raise BadZipFile("Bad magic number for central directory")
            made_by = _u16(data, offset + 4)
            needed = _u16(data, offset + 6)
            flags = _u16(data, offset + 8)
            method = _u16(data, offset + 10)
            dos_time = _u16(data, offset + 12)
            dos_date = _u16(data, offset + 14)
            crc = _u32(data, offset + 16)
            compressed_size = _u32(data, offset + 20)
            file_size = _u32(data, offset + 24)
            name_size = _u16(data, offset + 28)
            extra_size = _u16(data, offset + 30)
            comment_size = _u16(data, offset + 32)
            disk_start = _u16(data, offset + 34)
            internal_attr = _u16(data, offset + 36)
            external_attr = _u32(data, offset + 38)
            local_offset = _u32(data, offset + 42)
            end = offset + 46 + name_size + extra_size + comment_size
            if end > len(data):
                raise BadZipFile("truncated central directory entry")
            if disk_start != 0:
                raise BadZipFile("multi-disk ZIP member is not supported")
            if (
                compressed_size == 0xFFFFFFFF
                or file_size == 0xFFFFFFFF
                or local_offset == 0xFFFFFFFF
            ):
                raise LargeZipFile("ZIP64 member is not runtime-owned")
            raw_name = data[offset + 46:offset + 46 + name_size]
            name = _decode_name(raw_name, flags)
            info = ZipInfo(name)
            info._raw_filename = raw_name
            info.create_system = made_by >> 8
            info.create_version = made_by & 0xFF
            info.extract_version = needed & 0xFF
            info.reserved = needed >> 8
            info.flag_bits = flags
            info.compress_type = method
            info.CRC = crc
            info.compress_size = compressed_size
            info.file_size = file_size
            info.volume = disk_start
            info.internal_attr = internal_attr
            info.external_attr = external_attr
            info.header_offset = local_offset + prefix
            info.extra = data[
                offset + 46 + name_size:offset + 46 + name_size + extra_size
            ]
            info.comment = data[
                offset + 46 + name_size + extra_size:end
            ]
            info.date_time = (
                ((dos_date >> 9) & 127) + 1980,
                (dos_date >> 5) & 15,
                dos_date & 31,
                (dos_time >> 11) & 31,
                (dos_time >> 5) & 63,
                (dos_time & 31) * 2,
            )
            self.filelist.append(info)
            self.NameToInfo[name] = info
            offset = end
            count += 1
        if offset != self.start_dir + central_size:
            raise BadZipFile("central directory size does not match its entries")

    def namelist(self):
        return [info.filename for info in self.filelist]

    def infolist(self):
        return self.filelist

    def getinfo(self, name):
        if name not in self.NameToInfo:
            raise KeyError("There is no item named " + repr(name) + " in the archive")
        return self.NameToInfo[name]

    def _member_data(self, info):
        if info.flag_bits & 1:
            raise NotImplementedError("encrypted ZIP members are not runtime-owned")
        if info.file_size > _MAX_MEMBER:
            raise BadZipFile("ZIP member exceeds the 64 MiB output limit")
        offset = info.header_offset
        if (
            offset < 0
            or offset + 30 > len(self._data)
            or self._data[offset:offset + 4] != b"PK\x03\x04"
        ):
            raise BadZipFile("Bad magic number for file header")
        local_flags = _u16(self._data, offset + 6)
        local_method = _u16(self._data, offset + 8)
        name_size = _u16(self._data, offset + 26)
        extra_size = _u16(self._data, offset + 28)
        if local_method != info.compress_type:
            raise BadZipFile(
                f"Compression method for {info.filename!r} differs "
                f"between the central directory ({info.compress_type}) "
                f"and the local file header ({local_method}).")
        if (local_flags ^ info.flag_bits) & ~_UTF8_NAME:
            raise BadZipFile("central and local ZIP headers disagree")
        start = offset + 30 + name_size + extra_size
        end = start + info.compress_size
        if start > self.start_dir or end > self.start_dir:
            raise BadZipFile("ZIP member payload overlaps the central directory")
        local_name = self._data[offset + 30:offset + 30 + name_size]
        if local_name != info._raw_filename:
            raise BadZipFile("central and local ZIP member names disagree")
        if end > len(self._data):
            raise BadZipFile("truncated ZIP member payload")
        compressed = self._data[start:end]
        try:
            if info.compress_type == ZIP_STORED:
                result = compressed
            elif info.compress_type == ZIP_DEFLATED:
                result = zlib.decompress(compressed, -zlib.MAX_WBITS)
            elif info.compress_type == ZIP_BZIP2:
                result = bz2.decompress(compressed)
            else:
                raise NotImplementedError(
                    "ZIP compression method is not runtime-owned: "
                    + str(info.compress_type)
                )
        except (OSError, zlib.error) as exc:
            raise BadZipFile(
                "invalid compressed data for file "
                + repr(info.filename)
                + ": "
                + str(exc)
            )
        if len(result) != info.file_size:
            raise BadZipFile("Bad uncompressed size for file " + repr(info.filename))
        if zlib.crc32(result) != info.CRC:
            raise BadZipFile("Bad CRC-32 for file " + repr(info.filename))
        return result

    def read(self, name, pwd=None):
        if pwd is not None:
            raise NotImplementedError("ZIP password handling is not runtime-owned")
        if self.fp is None:
            raise ValueError("Attempt to use ZIP archive that was already closed")
        info = name if isinstance(name, ZipInfo) else self.getinfo(name)
        if self._writing:
            raise ValueError("Can't read from the ZIP file while there is an open writing handle on it. "
                             "Close the writing handle before trying to read.")
        if self.mode != "r":
            self._data = _read_source(self.fp)
        return self._member_data(info)

    def open(self, name, mode="r", pwd=None, *, force_zip64=False):
        if mode not in ("r", "w"):
            raise ValueError('open() requires mode "r" or "w"')
        if mode == "r":
            return io.BytesIO(self.read(name, pwd=pwd))
        if pwd:
            raise ValueError("pwd is only supported for reading files")
        if self.fp is None:
            raise ValueError("Attempt to use ZIP archive that was already closed")
        if isinstance(name, ZipInfo):
            info = name
        else:
            info = ZipInfo(name)
            info.compress_type = self.compression
            info.compress_level = self.compresslevel
        return self._open_to_write(info, force_zip64)

    def _open_to_write(self, info, force_zip64):
        if force_zip64 and not self._allowZip64:
            raise ValueError("force_zip64 is True, but allowZip64 was False when opening the ZIP file.")
        if self._writing:
            raise ValueError("Can't write to the ZIP file while there is another write handle open on it. "
                             "Close the first handle before opening another.")
        info.compress_size = 0
        info.CRC = 0
        info.flag_bits &= _UTF8_NAME
        if not info.filename.isascii():
            info.flag_bits |= _UTF8_NAME
        if not self._seekable:
            info.flag_bits |= _DATA_DESCRIPTOR
        if not info.external_attr:
            info.external_attr = 0o600 << 16
        # The compressed member can be larger than the original.
        zip64 = force_zip64 or info.file_size * 1.05 > ZIP64_LIMIT
        if zip64 and not self._allowZip64:
            raise LargeZipFile("Filesize would require ZIP64 extensions")
        self._begin_member(info, zip64)
        self._writing = True
        return _ZipWriteFile(self, info, zip64)

    def _begin_member(self, info, zip64):
        if self.mode == "r":
            raise ValueError("write() requires mode 'w', 'x', or 'a'")
        if self._seekable:
            self.fp.seek(self.start_dir)
        info.header_offset = self.fp.tell()
        if info.filename in self.NameToInfo:
            import warnings
            warnings.warn("Duplicate name: " + repr(info.filename), stacklevel=3)
        _check_compression(info.compress_type)
        self._modified = True
        self.fp.write(info.FileHeader(zip64))

    def extract(self, member, path=None, pwd=None):
        info = member if isinstance(member, ZipInfo) else self.getinfo(member)
        root = "." if path is None else path
        target = _safe_target(root, info.filename)
        if info.is_dir():
            os.makedirs(target, exist_ok=True)
            return target
        parent = os.path.dirname(target)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with builtins.open(target, "wb") as destination:
            destination.write(self.read(info, pwd=pwd))
        return target

    def extractall(self, path=None, members=None, pwd=None):
        selected = self.filelist if members is None else members
        for member in selected:
            self.extract(member, path=path, pwd=pwd)

    def testzip(self):
        for info in self.filelist:
            if info.is_dir():
                continue
            try:
                self._member_data(info)
            except BadZipFile:
                return info.filename
        return None

    def printdir(self, file=None):
        print("%-46s %19s %12s" % ("File Name", "Modified    ", "Size"), file=file)
        for info in self.filelist:
            date = "%d-%02d-%02d %02d:%02d:%02d" % info.date_time[:6]
            print("%-46s %s %12d" % (info.filename, date, info.file_size), file=file)

    def _check_writable(self):
        if self.fp is None:
            raise ValueError("Attempt to write to ZIP archive that was already closed")
        if self._writing:
            raise ValueError("Can't write to ZIP archive while an open writing handle exists")

    def write(self, filename, arcname=None, compress_type=None, compresslevel=None):
        self._check_writable()
        info = ZipInfo.from_file(filename, arcname, strict_timestamps=self._strict_timestamps)
        if info.is_dir():
            self.mkdir(info)
            return
        info.compress_type = self.compression if compress_type is None else compress_type
        info.compress_level = self.compresslevel if compresslevel is None else compresslevel
        with builtins.open(filename, "rb") as source:
            with self.open(info, "w") as target:
                while True:
                    chunk = source.read(65536)
                    if not chunk:
                        break
                    target.write(chunk)

    def writestr(self, zinfo_or_arcname, data, compress_type=None,
                 compresslevel=None):
        if isinstance(data, str):
            data = data.encode("utf-8")
        if isinstance(zinfo_or_arcname, ZipInfo):
            info = zinfo_or_arcname
        else:
            info = ZipInfo(zinfo_or_arcname)
            epoch = os.environ.get("SOURCE_DATE_EPOCH")
            if epoch:
                info.date_time = tuple(time.gmtime(int(epoch))[:6])
            else:
                info.date_time = tuple(time.localtime(time.time())[:6])
            info.compress_type = self.compression
            info.compress_level = self.compresslevel
            if info.is_dir():
                info.external_attr = 0o40775 << 16 | 0x10
            else:
                info.external_attr = 0o600 << 16
        self._check_writable()
        if compress_type is not None:
            info.compress_type = compress_type
        if compresslevel is not None:
            info.compress_level = compresslevel
        info.file_size = len(data)
        with self.open(info, "w") as target:
            target.write(data)

    def mkdir(self, zinfo_or_directory_name, mode=511):
        if isinstance(zinfo_or_directory_name, ZipInfo):
            info = zinfo_or_directory_name
            if not info.is_dir():
                raise ValueError("The given ZipInfo does not describe a directory")
        elif isinstance(zinfo_or_directory_name, str):
            name = zinfo_or_directory_name
            if not name.endswith("/"):
                name += "/"
            info = ZipInfo(name)
            info.external_attr = ((0o40000 | mode) & 0xFFFF) << 16 | 0x10
        else:
            raise TypeError("Expected type str or ZipInfo")
        if self.fp is None:
            raise ValueError("Attempt to write to ZIP archive that was already closed")
        if self._writing:
            raise ValueError("Can't write to ZIP archive while an open writing handle exists.")
        self._begin_member(info, False)
        self.filelist.append(info)
        self.NameToInfo[info.filename] = info
        self.start_dir = self.fp.tell()

    def _write_directory(self):
        count = len(self.filelist)
        too_large = "Files count" if count > ZIP_FILECOUNT_LIMIT else ""
        for info in self.filelist:
            if info.file_size > ZIP64_LIMIT or info.compress_size > ZIP64_LIMIT:
                too_large = "Filesize"
            elif info.header_offset > ZIP64_LIMIT:
                too_large = "Zipfile size"
        if self.start_dir > ZIP64_LIMIT:
            too_large = "Central directory offset"
        if too_large:
            raise LargeZipFile(too_large + " would require ZIP64 extensions")
        if self._seekable:
            self.fp.seek(self.start_dir)
        for info in self.filelist:
            self.fp.write(info._central_entry())
        size = self.fp.tell() - self.start_dir
        self.fp.write(b"PK\x05\x06" + _little(0, 4) + _little(count, 2)
                      + _little(count, 2) + _little(size, 4)
                      + _little(self.start_dir, 4)
                      + _little(len(self._comment), 2) + self._comment)
        if self.mode == "a":
            self.fp.truncate()
        self.fp.flush()

    def close(self):
        if self.fp is None:
            return
        if self._writing:
            raise ValueError("Can't close the ZIP file while there is an open writing handle on it. "
                             "Close the writing handle before closing the zip.")
        try:
            if self.mode != "r" and self._modified:
                self._write_directory()
        finally:
            self._close_file()

    def __del__(self):
        self.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()


def is_zipfile(filename):
    try:
        ZipFile(filename).close()
        return True
    except (OSError, BadZipFile, LargeZipFile, NotImplementedError):
        return False


__all__ = [
    "BadZipFile",
    "BadZipfile",
    "LargeZipFile",
    "ZipInfo",
    "ZipFile",
    "is_zipfile",
    "ZIP_STORED",
    "ZIP_DEFLATED",
    "ZIP_BZIP2",
    "ZIP_LZMA",
]

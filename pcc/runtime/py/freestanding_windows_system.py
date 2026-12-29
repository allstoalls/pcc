"""Windows path metadata, reparse points and OS identity."""

from pcc import i64
from pcc.extern import c_abi_export, c_ptr, c_int, c_int64, extern
from pcc.unsafe import (
    malloc, free, null, ptr_is_null, ptr_to_int, ptr_add, stack_alloc,
    load_i8, load_i32, load_i64, store_i8, store_i32, store_i64, cstr,
)

__pcc_freestanding__ = True

CreateFileW = extern("CreateFileW", (c_ptr, c_int, c_int, c_ptr, c_int, c_int, c_ptr), c_ptr)
CloseHandle = extern("CloseHandle", (c_ptr,), c_int)
DeviceIoControl = extern("DeviceIoControl", (c_ptr, c_int, c_ptr, c_int, c_ptr, c_int, c_ptr, c_ptr), c_int)
GetComputerNameW = extern("GetComputerNameW", (c_ptr, c_ptr), c_int)
RtlGetVersion = extern("RtlGetVersion", (c_ptr,), c_int)
GetFinalPathNameByHandleW = extern("GetFinalPathNameByHandleW", (c_ptr, c_ptr, c_int, c_int), c_int)
GetLastError = extern("GetLastError", (), c_int)
GetFileAttributesW = extern("GetFileAttributesW", (c_ptr,), c_int)
GetFileInformationByHandleEx = extern("GetFileInformationByHandleEx", (c_ptr, c_int, c_ptr, c_int), c_int)
GetFileInformationByHandle = extern("GetFileInformationByHandle", (c_ptr, c_ptr), c_int)
GetFileType = extern("GetFileType", (c_ptr,), c_int)
FindFirstFileW = extern("FindFirstFileW", (c_ptr, c_ptr), c_ptr)
FindClose = extern("FindClose", (c_ptr,), c_int)
GetFullPathNameW = extern("GetFullPathNameW", (c_ptr, c_int, c_ptr, c_ptr), c_int)
utf16 = extern("pcc_win_utf16", (c_ptr,), c_ptr)
utf8 = extern("pcc_win_utf8", (c_ptr,), c_ptr)
error = extern("pcc_win_error", (), c_int64)
error_code = extern("pcc_win_error_code", (c_int64,), c_int64)
fd_handle = extern("pcc_win_fd_handle", (c_int64,), c_ptr)


@c_abi_export("pcc_win_stat_size")
def stat_size(path: c_ptr) -> i64:
    if ptr_is_null(path):
        return -14
    wide = utf16(path)
    if ptr_is_null(wide):
        return -22
    # FILE_READ_ATTRIBUTES, full sharing, OPEN_EXISTING, BACKUP_SEMANTICS.
    # No OPEN_REPARSE_POINT: stat/getsize must follow symbolic links.
    handle = CreateFileW(wide, 128, 7, null(), 3, 33554432, null())
    failure: i64 = error() if ptr_to_int(handle) == -1 else 0
    free(wide)
    if failure:
        return failure
    info = stack_alloc(24)
    status: i64 = GetFileInformationByHandleEx(handle, 1, info, 24)
    result: i64 = 0
    if status == 0:
        result = error()
    elif load_i8(info, 21) == 0:
        # FILE_STANDARD_INFO.EndOfFile; directory st_size is zero on Windows.
        result = load_i64(info, 8)
    CloseHandle(handle)
    return result


# The record os.py reads: one i64 slot for each field, by byte offset. It
# matches the POSIX fstat_fields record; blksize, blocks, rdev, flags and gen
# do not exist here, so their places hold the Windows fields.
_MODE = 0
_INO = 8
_DEV = 16
_NLINK = 24
_SIZE = 48
_ATIME = 56
_MTIME = 72
_CTIME = 88
_INO_HIGH = 104
_ATTRIBUTES = 128
_REPARSE_TAG = 136
_BIRTHTIME = 144
_RECORD_SIZE = 160

_ATTRIBUTE_READONLY = 1
_ATTRIBUTE_DIRECTORY = 16
_ATTRIBUTE_REPARSE_POINT = 1024
_TAG_SYMLINK = 2684354572
_TAG_NAME_SURROGATE = 536870912


@c_abi_export("pcc_windows_stat_clear")
def stat_clear(output: c_ptr) -> None:
    offset: i64 = 0
    while offset < _RECORD_SIZE:
        store_i64(output, offset, 0)
        offset = offset + 8


@c_abi_export("pcc_windows_stat_time")
def stat_time(output: c_ptr, offset: i64, ticks: i64) -> None:
    # A FILETIME counts 100ns intervals since 1601-01-01.
    seconds: i64 = ticks // 10000000
    store_i64(output, offset, seconds - 11644473600)
    store_i64(output, offset + 8, (ticks - seconds * 10000000) * 100)


@c_abi_export("pcc_windows_stat_two_words")
def two_words(buffer: c_ptr, high: i64, low: i64) -> i64:
    return ((load_i32(buffer, high) & 4294967295) << 32) | (load_i32(buffer, low) & 4294967295)


@c_abi_export("pcc_windows_stat_attributes")
def stat_attributes(output: c_ptr, attributes: i64, tag: i64) -> None:
    mode: i64 = 32768 | 438  # S_IFREG, 0666
    if attributes & _ATTRIBUTE_READONLY:
        mode = 32768 | 292  # 0444
    if attributes & _ATTRIBUTE_DIRECTORY:
        mode = (mode & 511) | 16384 | 73  # S_IFDIR, 0111
    if attributes & _ATTRIBUTE_REPARSE_POINT and tag == _TAG_SYMLINK:
        mode = (mode & 511) | 40960  # S_IFLNK
    store_i64(output, _MODE, mode)
    store_i64(output, _ATTRIBUTES, attributes)
    store_i64(output, _REPARSE_TAG, tag)


@c_abi_export("pcc_windows_stat_handle")
def stat_handle(handle: c_ptr, tag: i64, output: c_ptr) -> i64:
    """Fill the record of an open disk file."""
    info = stack_alloc(56)  # BY_HANDLE_FILE_INFORMATION
    basic = stack_alloc(40)  # FILE_BASIC_INFO
    identity = stack_alloc(24)  # FILE_ID_INFO
    if (GetFileInformationByHandle(handle, info) == 0
            or GetFileInformationByHandleEx(handle, 0, basic, 40) == 0):
        code: i64 = GetLastError()
        if code == 1 or code == 50 or code == 87:
            # A volume or a physical disk answers neither: a block device.
            stat_clear(output)
            store_i64(output, _MODE, 24576)
            return 0
        return error_code(code)
    stat_clear(output)
    stat_attributes(output, load_i32(info, 0) & 4294967295, tag)
    store_i64(output, _SIZE, two_words(info, 32, 36))
    store_i64(output, _NLINK, load_i32(info, 40) & 4294967295)
    stat_time(output, _BIRTHTIME, load_i64(basic, 0))
    stat_time(output, _ATIME, load_i64(basic, 8))
    stat_time(output, _MTIME, load_i64(basic, 16))
    stat_time(output, _CTIME, load_i64(basic, 24))
    if GetFileInformationByHandleEx(handle, 18, identity, 24):
        store_i64(output, _DEV, load_i64(identity, 0))
        store_i64(output, _INO, load_i64(identity, 8))
        store_i64(output, _INO_HIGH, load_i64(identity, 16))
    else:
        store_i64(output, _DEV, load_i32(info, 28) & 4294967295)
    if load_i64(output, _INO) == 0 and load_i64(output, _INO_HIGH) == 0:
        store_i64(output, _INO, two_words(info, 44, 48))
    return 0


@c_abi_export("pcc_windows_stat_device")
def stat_device(kind: i64, directory: i64, output: c_ptr) -> None:
    """The record of a console, a pipe or another handle that is no disk file."""
    stat_clear(output)
    if directory:
        store_i64(output, _MODE, 16384)  # \\.\pipe\ itself
    elif kind == 2:
        store_i64(output, _MODE, 8192)  # S_IFCHR
    elif kind == 3:
        store_i64(output, _MODE, 4096)  # S_IFIFO


@c_abi_export("pcc_windows_stat_from_directory")
def stat_from_directory(wide: c_ptr, follow: i64, output: c_ptr) -> i64:
    """Read a file that cannot be opened from its directory entry; 1 if done."""
    data = stack_alloc(592)  # WIN32_FIND_DATAW
    search = FindFirstFileW(wide, data)
    if ptr_to_int(search) == -1:
        return 0
    FindClose(search)
    attributes: i64 = load_i32(data, 0) & 4294967295
    tag: i64 = 0
    if attributes & _ATTRIBUTE_REPARSE_POINT:
        tag = load_i32(data, 36) & 4294967295
        if follow or not tag & _TAG_NAME_SURROGATE:
            return 0
    stat_clear(output)
    stat_attributes(output, attributes, tag)
    store_i64(output, _SIZE, two_words(data, 28, 32))
    stat_time(output, _BIRTHTIME, two_words(data, 8, 4))
    stat_time(output, _ATIME, two_words(data, 16, 12))
    stat_time(output, _MTIME, two_words(data, 24, 20))
    return 1


@c_abi_export("pcc_windows_stat_executable")
def stat_executable(wide: c_ptr) -> i64:
    """Whether CreateProcessW runs files with this name's extension."""
    length: i64 = 0
    while u16(wide, length * 2):
        length = length + 1
    # The last component loses its trailing dots and spaces, except in \\?\ paths.
    if not (length >= 4 and u16(wide, 0) == 92 and u16(wide, 2) == 92
            and (u16(wide, 4) == 63 or u16(wide, 4) == 46) and u16(wide, 6) == 92):
        while length > 0 and (u16(wide, length * 2 - 2) == 46 or u16(wide, length * 2 - 2) == 32):
            length = length - 1
    if length < 4 or u16(wide, length * 2 - 8) != 46:
        return 0
    suffix: i64 = 0
    index: i64 = 3
    while index > 0:
        unit: i64 = u16(wide, (length - index) * 2)
        if unit >= 65 and unit <= 90:
            unit = unit + 32
        suffix = suffix * 65536 + unit
        index = index - 1
    if suffix == 101 * 4294967296 + 120 * 65536 + 101:  # exe
        return 1
    if suffix == 98 * 4294967296 + 97 * 65536 + 116:  # bat
        return 1
    if suffix == 99 * 4294967296 + 109 * 65536 + 100:  # cmd
        return 1
    return 1 if suffix == 99 * 4294967296 + 111 * 65536 + 109 else 0  # com


@c_abi_export("pcc_windows_stat_open")
def stat_open(wide: c_ptr, follow: i64, output: c_ptr) -> i64:
    # FILE_FLAG_BACKUP_SEMANTICS opens directories too.
    flags: i64 = 33554432 if follow else 35651584
    unhandled: i64 = 0
    handle = CreateFileW(wide, 128, 7, null(), 3, flags, null())
    if ptr_to_int(handle) == -1:
        code: i64 = GetLastError()
        if (code == 5 or code == 32) and stat_from_directory(wide, follow, output):
            return 0
        if code == 87:
            # \\.\con needs read access as well.
            handle = CreateFileW(wide, -2147483520, 3, null(), 3, flags, null())
        elif code == 1920 and follow:
            # No driver follows this reparse point: describe the point itself.
            follow = 0
            unhandled = 1
            handle = CreateFileW(wide, 128, 7, null(), 3, 35651584, null())
        if ptr_to_int(handle) == -1:
            return error_code(code)
    kind: i64 = GetFileType(handle)
    if kind != 1:
        failure: i64 = GetLastError() if kind == 0 else 0
        if failure == 0:
            attributes: i64 = GetFileAttributesW(wide)
            stat_device(kind, 0 if attributes == -1 else attributes & _ATTRIBUTE_DIRECTORY, output)
        CloseHandle(handle)
        return error_code(failure) if failure else 0
    tag: i64 = 0
    if not follow:
        information = stack_alloc(8)  # FILE_ATTRIBUTE_TAG_INFO
        if GetFileInformationByHandleEx(handle, 9, information, 8) == 0:
            refused: i64 = GetLastError()
            if refused != 1 and refused != 50 and refused != 87:
                CloseHandle(handle)
                return error_code(refused)
        elif load_i32(information, 0) & _ATTRIBUTE_REPARSE_POINT:
            tag = load_i32(information, 4) & 4294967295
            if tag & _TAG_NAME_SURROGATE:
                if unhandled:
                    CloseHandle(handle)
                    return error_code(1920)
            elif not unhandled:
                # Not a link under another name: lstat describes its target.
                CloseHandle(handle)
                return stat_open(wide, 1, output)
    status: i64 = stat_handle(handle, tag, output)
    CloseHandle(handle)
    return status


@c_abi_export("pcc_windows_stat_path")
def stat_path(path: c_ptr, follow: i64, output: c_ptr) -> i64:
    if ptr_is_null(path):
        return -14
    wide = utf16(path)
    if ptr_is_null(wide):
        return -22
    status: i64 = stat_open(wide, follow, output)
    if status == 0:
        mode: i64 = load_i64(output, _MODE)
        if mode & 32768 and not load_i64(output, _ATTRIBUTES) & _ATTRIBUTE_DIRECTORY:
            if stat_executable(wide):
                store_i64(output, _MODE, mode | 73)
        # A path's st_ctime is its creation time.
        store_i64(output, _CTIME, load_i64(output, _BIRTHTIME))
        store_i64(output, _CTIME + 8, load_i64(output, _BIRTHTIME + 8))
    free(wide)
    return status


@c_abi_export("pcc_win_stat_fields")
def stat_fields(path: c_ptr, output: c_ptr) -> i64:
    return stat_path(path, 1, output)


@c_abi_export("pcc_win_lstat_fields")
def lstat_fields(path: c_ptr, output: c_ptr) -> i64:
    return stat_path(path, 0, output)


@c_abi_export("pcc_win_fstat_fields")
def fstat_fields(fd: i64, output: c_ptr) -> i64:
    handle = fd_handle(fd)
    if ptr_to_int(handle) == -1:
        return -9
    kind: i64 = GetFileType(handle)
    if kind == 1:
        return stat_handle(handle, 0, output)
    failure: i64 = GetLastError() if kind == 0 else 0
    if failure:
        return error_code(failure)
    stat_device(kind, 0, output)
    return 0


@c_abi_export("pcc_win_is_symlink")
def is_symlink(path: c_ptr) -> i64:
    return 1 if lstat_kind(path) == 3 else 0


@c_abi_export("pcc_win_lstat_kind")
def lstat_kind(path: c_ptr) -> i64:
    if ptr_is_null(path):
        return 0
    wide = utf16(path)
    if ptr_is_null(wide):
        return 0
    # OPEN_REPARSE_POINT + BACKUP_SEMANTICS opens the link even if dangling.
    handle = CreateFileW(wide, 128, 7, null(), 3, 35651584, null())
    failed: i64 = 1 if ptr_to_int(handle) == -1 else 0
    free(wide)
    if failed:
        return 0
    info = stack_alloc(8)
    status: i64 = GetFileInformationByHandleEx(handle, 9, info, 8)
    result: i64 = 0
    if status != 0:
        # FILE_ATTRIBUTE_TAG_INFO.ReparseTag == IO_REPARSE_TAG_SYMLINK.
        # Junctions and other reparse points do not satisfy os.path.islink.
        if (load_i32(info, 4) & 4294967295) == 2684354572:
            result = 3
        elif load_i32(info, 0) & 16:
            result = 2
        else:
            result = 1
    CloseHandle(handle)
    return result


@c_abi_export("pcc_windows_system_u16")
def u16(buffer: c_ptr, offset: i64) -> i64:
    return (load_i8(buffer, offset) & 255) | ((load_i8(buffer, offset + 1) & 255) * 256)


@c_abi_export("pcc_windows_system_copy")
def copy(out: c_ptr, text: c_ptr, capacity: i64) -> i64:
    index: i64 = 0
    while index < capacity:
        value: i64 = load_i8(text, index)
        store_i8(out, index, value)
        if value == 0:
            return index
        index = index + 1
    return -34


@c_abi_export("pcc_win_readlink")
def readlink(path: c_ptr, output: c_ptr, capacity: i64) -> i64:
    """The target of a symbolic link or a junction; -95 for other files that
    redirect to another."""
    wide = utf16(path)
    if ptr_is_null(wide):
        return error_code(123)  # ERROR_INVALID_NAME
    handle = CreateFileW(wide, 0, 7, null(), 3, 35651584, null())
    failure: i64 = error() if ptr_to_int(handle) == -1 else 0
    free(wide)
    if failure:
        return failure
    buffer = malloc(16384)
    if ptr_is_null(buffer):
        CloseHandle(handle)
        return -12
    count = stack_alloc(4)
    status: i64 = DeviceIoControl(handle, 589992, null(), 0, buffer, 16384, count, null())
    if status == 0:
        failure = error()
        free(buffer)
        CloseHandle(handle)
        return failure
    CloseHandle(handle)
    tag: i64 = load_i32(buffer, 0) & 4294967295
    base: i64 = 0
    if tag == 2684354572:
        base = 20
    elif tag == 2684354563:
        base = 16
    else:
        free(buffer)
        return -95
    # The substitute name is what the system follows. The print name beside it
    # is only for display and may be missing.
    offset: i64 = u16(buffer, 8)
    size: i64 = u16(buffer, 10)
    if base + offset + size > load_i32(count, 0) or size & 1:
        free(buffer)
        return -5
    text = malloc(size + 2)
    if ptr_is_null(text):
        free(buffer)
        return -12
    index: i64 = 0
    while index < size:
        store_i8(text, index, load_i8(buffer, base + offset + index))
        index = index + 1
    store_i8(text, size, 0)
    store_i8(text, size + 1, 0)
    converted = utf8(text)
    free(text)
    free(buffer)
    if ptr_is_null(converted):
        return -22
    if (load_i8(converted, 0) == 92 and load_i8(converted, 1) == 63
            and load_i8(converted, 2) == 63 and load_i8(converted, 3) == 92):
        store_i8(converted, 1, 92)  # \??\ -> \\?\
    index = 0
    while index < capacity and load_i8(converted, index) != 0:
        store_i8(output, index, load_i8(converted, index))
        index = index + 1
    free(converted)
    return index


@c_abi_export("pcc_win_full_path")
def full_path(path: c_ptr, output: c_ptr, capacity: i64) -> c_ptr:
    wide = utf16(cstr(".") if load_i8(path, 0) == 0 else path)
    if ptr_is_null(wide):
        return null()
    size: i64 = GetFullPathNameW(wide, 0, null(), null())
    if size <= 0:
        free(wide)
        return null()
    buffer = malloc((size + 1) * 2)
    if ptr_is_null(buffer):
        free(wide)
        return null()
    actual: i64 = GetFullPathNameW(wide, size + 1, buffer, null())
    free(wide)
    if actual <= 0 or actual > size:
        free(buffer)
        return null()
    text = utf8(buffer)
    free(buffer)
    if ptr_is_null(text):
        return null()
    result: i64 = copy(output, text, capacity)
    free(text)
    if result >= 0:
        return output
    return null()


@c_abi_export("pcc_windows_system_decimal")
def decimal(output: c_ptr, value: i64) -> i64:
    temporary = stack_alloc(32)
    count: i64 = 0
    while True:
        store_i8(temporary, count, 48 + value % 10)
        value = value // 10
        count = count + 1
        if value == 0:
            break
    index: i64 = 0
    while index < count:
        store_i8(output, index, load_i8(temporary, count - index - 1))
        index = index + 1
    store_i8(output, count, 0)
    return count


@c_abi_export("pcc_win_uname")
def uname(buffer: c_ptr) -> i64:
    index: i64 = 0
    while index < 325:
        store_i8(buffer, index, 0)
        index = index + 1
    copy(buffer, cstr("Windows"), 65)
    copy(ptr_add(buffer, 260), cstr("x86_64"), 65)
    wide = stack_alloc(512)
    size = stack_alloc(4)
    store_i32(size, 0, 256)
    if GetComputerNameW(wide, size):
        text = utf8(wide)
        if not ptr_is_null(text):
            copy(ptr_add(buffer, 65), text, 65)
            free(text)
    version = stack_alloc(284)
    index = 0
    while index < 284:
        store_i8(version, index, 0)
        index = index + 1
    store_i32(version, 0, 284)
    if RtlGetVersion(version) != 0:
        return -5
    release = ptr_add(buffer, 130)
    offset: i64 = decimal(release, load_i32(version, 4))
    store_i8(release, offset, 46)
    offset = offset + 1
    offset = offset + decimal(ptr_add(release, offset), load_i32(version, 8))
    store_i8(release, offset, 46)
    decimal(ptr_add(release, offset + 1), load_i32(version, 12))
    copy(ptr_add(buffer, 195), release, 65)
    return 0


@c_abi_export("pcc_win_uname_field")
def uname_field(buffer: c_ptr, index: i64) -> c_ptr:
    if index < 0 or index >= 5:
        return null()
    return ptr_add(buffer, index * 65)


@c_abi_export("pcc_windows_system_final_path")
def final_path(handle: c_ptr, output: c_ptr, capacity: i64, keep_prefix: i64) -> c_ptr:
    """Write an opened file's resolved path; the caller owns the handle."""
    size: i64 = GetFinalPathNameByHandleW(handle, null(), 0, 0)
    if size <= 0:
        return null()
    buffer = malloc((size + 1) * 2)
    if ptr_is_null(buffer):
        return null()
    actual: i64 = GetFinalPathNameByHandleW(handle, buffer, size + 1, 0)
    if actual <= 0 or actual > size:
        free(buffer)
        return null()
    text = utf8(buffer)
    free(buffer)
    if ptr_is_null(text):
        return null()
    start: i64 = 0
    prefix: i64 = 0
    if not keep_prefix and load_i8(text, 0) == 92 and load_i8(text, 1) == 92 and load_i8(text, 2) == 63 and load_i8(text, 3) == 92:
        start = 4
        if load_i8(text, 4) == 85 and load_i8(text, 5) == 78 and load_i8(text, 6) == 67 and load_i8(text, 7) == 92:
            start = 8
            prefix = 2
    if capacity <= prefix:
        free(text)
        return null()
    if prefix:
        store_i8(output, 0, 92)
        store_i8(output, 1, 92)
    result: i64 = copy(ptr_add(output, prefix), ptr_add(text, start), capacity - prefix)
    free(text)
    if result >= 0:
        return output
    return null()


@c_abi_export("pcc_win_resolved_path")
def resolved_path(path: c_ptr, output: c_ptr, capacity: i64) -> i64:
    """Write the path of an existing file without links; 0 or an error."""
    wide = utf16(path)
    if ptr_is_null(wide):
        return error_code(123)  # ERROR_INVALID_NAME
    # FILE_FLAG_BACKUP_SEMANTICS opens directories as well.
    handle = CreateFileW(wide, 0, 0, null(), 3, 33554432, null())
    status: i64 = error() if ptr_to_int(handle) == -1 else 0
    free(wide)
    if status != 0:
        return status
    if ptr_is_null(final_path(handle, output, capacity, 1)):
        status = error()
    CloseHandle(handle)
    return status


@c_abi_export("pcc_win_directory_entry_name")
def directory_entry_name(path: c_ptr, output: c_ptr, capacity: i64) -> i64:
    """Write the name that the directory has for a file; 0 or an error."""
    wide = utf16(path)
    if ptr_is_null(wide):
        return error_code(123)  # ERROR_INVALID_NAME
    data = stack_alloc(592)
    search = FindFirstFileW(wide, data)
    status: i64 = error() if ptr_to_int(search) == -1 else 0
    free(wide)
    if status != 0:
        return status
    FindClose(search)
    name = utf8(ptr_add(data, 44))
    if ptr_is_null(name):
        return -12
    status = copy(output, name, capacity)
    free(name)
    return 0 if status >= 0 else status


@c_abi_export("pcc_windows_system_path_root_length")
def path_root_length(path: c_ptr, length: i64) -> i64:
    """Keep drive and UNC share roots intact while walking up ancestors."""
    start: i64 = 0
    if length >= 4 and load_i8(path, 0) == 92 and load_i8(path, 1) == 92:
        if (load_i8(path, 2) == 63 or load_i8(path, 2) == 46) and load_i8(path, 3) == 92:
            start = 4
            if length >= 8 and (load_i8(path, 4) | 32) == 117 and (load_i8(path, 5) | 32) == 110 and (load_i8(path, 6) | 32) == 99 and load_i8(path, 7) == 92:
                start = 8
    if length >= start + 3 and load_i8(path, start + 1) == 58 and load_i8(path, start + 2) == 92:
        return start + 3
    if length >= 2 and load_i8(path, 0) == 92 and load_i8(path, 1) == 92:
        if start == 0:
            start = 2
        cursor: i64 = start
        components: i64 = 0
        while cursor < length:
            if load_i8(path, cursor) == 92:
                components = components + 1
                if components == 2:
                    return cursor + 1
            cursor = cursor + 1
        return length
    if length and load_i8(path, 0) == 92:
        return 1
    return 0


@c_abi_export("pcc_windows_system_resolve_reparse_tail")
def resolve_reparse_tail(path: c_ptr, end: i64, length: i64, output: c_ptr, capacity: i64, links: i64, keep_prefix: i64) -> c_ptr:
    # An existing reparse point may have a missing target, so opening it is
    # insufficient. Resolve the stored target and append the unresolved tail.
    target = malloc(131072)
    if ptr_is_null(target):
        return null()
    saved: i64 = load_i8(path, end)
    store_i8(path, end, 0)
    target_len: i64 = readlink(path, target, 131071)
    store_i8(path, end, saved)
    if target_len <= 0 or target_len >= 131071:
        free(target)
        return null()
    store_i8(target, target_len, 0)
    if target_len >= 4 and load_i8(target, 0) == 92 and load_i8(target, 1) == 63 and load_i8(target, 2) == 63 and load_i8(target, 3) == 92:
        store_i8(target, 1, 92)  # NT substitute name: \??\ -> \\?\
    prefix: i64 = end
    while prefix > 0 and load_i8(path, prefix - 1) != 92:
        prefix = prefix - 1
    if target_len >= 2 and (load_i8(target, 1) == 58 or (load_i8(target, 0) == 92 and load_i8(target, 1) == 92)):
        prefix = 0
    elif load_i8(target, 0) == 92 or load_i8(target, 0) == 47:
        # A rooted target keeps the link's drive/share, not the process drive.
        root: i64 = path_root_length(path, length)
        prefix = root - 1 if root > 0 else 0
    tail: i64 = end
    while tail < length and load_i8(path, tail) == 92:
        tail = tail + 1
    joined_len: i64 = prefix + target_len + (1 if tail < length else 0) + length - tail
    if joined_len >= 131072:
        free(target)
        return null()
    joined = malloc(joined_len + 1)
    if ptr_is_null(joined):
        free(target)
        return null()
    index: i64 = 0
    while index < prefix:
        store_i8(joined, index, load_i8(path, index))
        index = index + 1
    cursor: i64 = 0
    while cursor < target_len:
        byte: i64 = load_i8(target, cursor)
        store_i8(joined, index, 92 if byte == 47 else byte)
        index = index + 1
        cursor = cursor + 1
    free(target)
    if tail < length:
        store_i8(joined, index, 92)
        index = index + 1
        while tail < length:
            store_i8(joined, index, load_i8(path, tail))
            index = index + 1
            tail = tail + 1
    store_i8(joined, index, 0)
    result = realpath_impl(joined, output, capacity, links + 1, keep_prefix)
    free(joined)
    return result


@c_abi_export("pcc_windows_system_realpath_impl")
def realpath_impl(path: c_ptr, output: c_ptr, capacity: i64, links: i64, keep_prefix: i64) -> c_ptr:
    # GetFullPathNameW supplies drive-relative/current-directory semantics.
    # Keep its complete path while trying successively shorter ancestors:
    # resolving only the original missing path loses symlinks in its parents.
    absolute = malloc(131072)
    if ptr_is_null(absolute):
        return null()
    if ptr_is_null(full_path(path, absolute, 131072)):
        free(absolute)
        return null()
    length: i64 = 0
    while load_i8(absolute, length) != 0:
        length = length + 1
    root: i64 = path_root_length(absolute, length)
    end: i64 = length
    while end >= root and end > 0:
        saved: i64 = load_i8(absolute, end)
        store_i8(absolute, end, 0)
        wide = utf16(absolute)
        store_i8(absolute, end, saved)
        if ptr_is_null(wide):
            free(absolute)
            return null()
        handle = CreateFileW(wide, 0, 7, null(), 3, 33554432, null())
        free(wide)
        if ptr_to_int(handle) != -1:
            resolved = final_path(handle, output, capacity, keep_prefix)
            CloseHandle(handle)
            if not ptr_is_null(resolved):
                used: i64 = 0
                while load_i8(output, used) != 0:
                    used = used + 1
                tail: i64 = end
                while tail < length and load_i8(absolute, tail) == 92:
                    tail = tail + 1
                if tail < length:
                    if used > 0 and load_i8(output, used - 1) != 92:
                        if used + 1 >= capacity:
                            free(absolute)
                            return null()
                        store_i8(output, used, 92)
                        used = used + 1
                    if copy(ptr_add(output, used), ptr_add(absolute, tail), capacity - used) < 0:
                        free(absolute)
                        return null()
                free(absolute)
                return output
        # Windows follows at most 63 reparse points. A non-strict resolution
        # retains the unresolved spelling when a chain cannot be followed.
        if links < 63:
            resolved = resolve_reparse_tail(absolute, end, length, output, capacity, links, keep_prefix)
            if not ptr_is_null(resolved):
                free(absolute)
                return output
        if end == root:
            break
        while end > root and load_i8(absolute, end - 1) == 92:
            end = end - 1
        while end > root and load_i8(absolute, end - 1) != 92:
            end = end - 1
        if end > root:
            end = end - 1
    # Non-strict realpath also preserves paths on inaccessible/missing drives.
    result: i64 = copy(output, absolute, capacity)
    free(absolute)
    if result >= 0:
        return output
    return null()


@c_abi_export("pcc_win_realpath")
def realpath(path: c_ptr, output: c_ptr, capacity: i64) -> c_ptr:
    keep_prefix: i64 = 0
    if load_i8(path, 0) == 92 and load_i8(path, 1) == 92 and load_i8(path, 2) == 63 and load_i8(path, 3) == 92:
        keep_prefix = 1
    return realpath_impl(path, output, capacity, 0, keep_prefix)

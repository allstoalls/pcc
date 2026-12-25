"""The read-only part of CPython's winreg over named Advapi32 APIs.

The native key is held in an owned raw cell, not a borrowed GC address.
All bytes handed to Win32 are copied into independent raw allocations.
No registry mutation, remote registry or privilege-changing API is admitted.
"""
from operator import index as _index

from pcc.extern import (
    extern as _extern, c_int as _c_int, c_int64 as _c_int64, c_obj as _c_obj, c_rawptr as _c_rawptr,
)
from pcc.unsafe import (
    atomic_load_i64 as _atomic_load, atomic_rmw_i64 as _atomic_exchange,
    free as _free, load_i32 as _load_i32, load_i64 as _load_i64,
    malloc as _malloc, ptr_is_null as _is_null, stack_alloc as _stack_alloc,
    store_i8 as _store_i8, store_i32 as _store_i32, store_i64 as _store_i64,
)

# CPython has these functions in C.
__pcc_builtin_functions__ = True

_RegOpenKeyExW = _extern("RegOpenKeyExW", (_c_rawptr, _c_rawptr, _c_int, _c_int, _c_rawptr), _c_int)
_RegQueryValueExW = _extern("RegQueryValueExW",
                         (_c_rawptr, _c_rawptr, _c_rawptr, _c_rawptr, _c_rawptr, _c_rawptr), _c_int)
_RegCloseKey = _extern("RegCloseKey", (_c_rawptr,), _c_int)
_FormatMessageW = _extern("FormatMessageW",
                        (_c_int, _c_rawptr, _c_int, _c_int, _c_rawptr, _c_int, _c_rawptr), _c_int)
_LocalFree = _extern("LocalFree", (_c_rawptr,), _c_rawptr)
_win_error_code = _extern("pcc_win_error_code", (_c_int64,), _c_int64)
_new_bytes = _extern("py_bytes_new", (_c_rawptr, _c_int64), _c_obj)
_error_pending = _extern("py_err_occurred", (), _c_int64)

# Win64 HKEY constants are sign-extended from the SDK's signed LONG values.
# Python presents the same unsigned pointer values as PyLong_FromVoidPtr.
HKEY_CLASSES_ROOT = 0xFFFFFFFF80000000
HKEY_CURRENT_USER = 0xFFFFFFFF80000001
HKEY_LOCAL_MACHINE = 0xFFFFFFFF80000002
HKEY_USERS = 0xFFFFFFFF80000003
HKEY_PERFORMANCE_DATA = 0xFFFFFFFF80000004
HKEY_CURRENT_CONFIG = 0xFFFFFFFF80000005
HKEY_DYN_DATA = 0xFFFFFFFF80000006

KEY_QUERY_VALUE = 0x0001
KEY_SET_VALUE = 0x0002
KEY_CREATE_SUB_KEY = 0x0004
KEY_ENUMERATE_SUB_KEYS = 0x0008
KEY_NOTIFY = 0x0010
KEY_CREATE_LINK = 0x0020
KEY_WOW64_64KEY = 0x0100
KEY_WOW64_32KEY = 0x0200
KEY_READ = 0x20019
KEY_WRITE = 0x20006
KEY_EXECUTE = KEY_READ
KEY_ALL_ACCESS = 0xF003F

REG_NONE = 0
REG_SZ = 1
REG_EXPAND_SZ = 2
REG_BINARY = 3
REG_DWORD = 4
REG_DWORD_LITTLE_ENDIAN = 4
REG_DWORD_BIG_ENDIAN = 5
REG_LINK = 6
REG_MULTI_SZ = 7
REG_RESOURCE_LIST = 8
REG_FULL_RESOURCE_DESCRIPTOR = 9
REG_RESOURCE_REQUIREMENTS_LIST = 10
REG_QWORD = 11
REG_QWORD_LITTLE_ENDIAN = 11

error = OSError
WindowsError = OSError

_DWORD_MAX = 0xFFFFFFFF
_WORD_MAX = 0xFFFFFFFFFFFFFFFF
_SIGNED_MAX = 0x7FFFFFFFFFFFFFFF
_SIGNED_MIN = -0x8000000000000000
_WORD_MODULUS = 0x10000000000000000
_READ_MASK = KEY_READ | KEY_WOW64_64KEY | KEY_WOW64_32KEY
_ERROR_MORE_DATA = 234
_ERROR_INVALID_DATA = 13
_HKEY_OWNER_TOKEN = object()


def _signed_address(value):
    if value < _SIGNED_MIN or value > _WORD_MAX:
        raise OverflowError("HKEY outside Win64 pointer range")
    return value - _WORD_MODULUS if value > _SIGNED_MAX else value


def _unsigned_address(value):
    return value + _WORD_MODULUS if value < 0 else value


def _i32(value, name):
    value = _index(value)
    if value < -2147483648 or value > 2147483647:
        raise OverflowError(name + " outside Win32 int range")
    return value


def _read_access(access):
    access = _index(access)
    if access < 0 or access > _DWORD_MAX:
        raise OverflowError("access outside Win32 REGSAM range")
    if access & ~_READ_MASK:
        raise NotImplementedError("winreg supports read-only registry access")
    return access


def _input_wide(value):
    if value is None:
        return 0
    if not isinstance(value, str):
        raise TypeError("registry names must be str or None")
    if "\0" in value:
        raise ValueError("embedded null character")
    data = value.encode("utf-16-le", "surrogatepass") + b"\0\0"
    address = _malloc(len(data))
    if _is_null(address):
        raise MemoryError("registry name buffer")
    try:
        # The GC owns data; Win32 receives only this independent raw copy.
        for offset in range(len(data)):
            _store_i8(address, offset, data[offset])
        return address
    except BaseException:
        _free(address)
        raise


def _copy_bytes(address, size):
    value = _new_bytes(address, size)
    if _error_pending():
        raise
    return value


def _win_message(status):
    slot = _stack_alloc(8)
    _store_i64(slot, 0, 0)
    # FORMAT_MESSAGE_ALLOCATE_BUFFER | FROM_SYSTEM | IGNORE_INSERTS.
    # Neutral/default language, as the CPython Windows error constructor.
    count = _FormatMessageW(0x1300, 0, status, 0x400, slot, 0, 0)
    address = _load_i64(slot, 0)
    if count == 0:
        return "Windows Error 0x" + format(status & _DWORD_MAX, "x")
    if not address:
        return "Windows Error 0x" + format(status & _DWORD_MAX, "x")
    try:
        text = _copy_bytes(address, count * 2).decode("utf-16-le", "surrogatepass")
        while text and (ord(text[-1]) <= 32 or text[-1] == "."):
            text = text[:-1]
        return text
    finally:
        _LocalFree(address)


def _fail(status):
    # Registry operations return LSTATUS, rather than using GetLastError.
    # Keep the exact Windows status in the existing exception dictionary.
    number = -_win_error_code(status)
    if number == 5:
        # The generic PCC Windows mapping uses EIO for unrecognized statuses.
        # CPython maps otherwise-unrecognized Win32 registry errors to EINVAL.
        number = 22
    exception = OSError(number, _win_message(status))
    exception.winerror = status & _DWORD_MAX
    raise exception


def _take_handle(slot):
    if not slot:
        return 0
    return _atomic_exchange("xchg", slot, 0, 0, "acq_rel")


def _peek_handle(slot):
    if not slot:
        return 0
    return _atomic_load(slot, 0, "acquire")


class HKEYType:
    """An owned HKEY, with explicit/context-managed close and finalization."""

    def __init__(self, token=None):
        if token is not _HKEY_OWNER_TOKEN:
            raise TypeError("cannot create HKEYType directly")
        self._slot = 0
        slot = _malloc(8)
        if _is_null(slot):
            raise MemoryError("HKEY owner")
        try:
            _store_i64(slot, 0, 0)
            self._slot = slot
        except BaseException:
            _free(slot)
            raise

    def __bool__(self):
        return _peek_handle(self._slot) != 0

    def __int__(self):
        return _unsigned_address(_peek_handle(self._slot))

    def Close(self):
        handle = _take_handle(self._slot)
        if handle:
            status = _RegCloseKey(handle)
            if status:
                _fail(status)

    def Detach(self):
        return _unsigned_address(_take_handle(self._slot))

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.Close()

    def _dispose(self):
        slot = getattr(self, "_slot", 0)
        if not slot:
            return
        self._slot = 0
        try:
            handle = _take_handle(slot)
            if handle:
                # Finalization ignores close status, as PyHKEY_dealloc does.
                _RegCloseKey(handle)
        finally:
            _free(slot)

    def __del__(self):
        self._dispose()


def _key_handle(key, allow_none=False):
    if key is None and allow_none:
        return 0
    if isinstance(key, HKEYType):
        return _peek_handle(key._slot)
    if not isinstance(key, int):
        raise TypeError("the object is not a HKEY")
    return _signed_address(key)


def OpenKey(key, sub_key, reserved=0, access=KEY_READ):
    handle = _key_handle(key)
    reserved = _i32(reserved, "reserved")
    access = _read_access(access)
    wide = _input_wide(sub_key)
    owner = None
    try:
        # The owner and its empty raw result cell exist before the API can
        # acquire a key. There is no managed allocation after ownership begins.
        owner = HKEYType(_HKEY_OWNER_TOKEN)
        status = _RegOpenKeyExW(handle, wide, reserved, access, owner._slot)
        if status:
            # On failure phkResult is not an acquired handle, regardless of
            # the contents of the output location.
            _store_i64(owner._slot, 0, 0)
            _fail(status)
        if not _peek_handle(owner._slot):
            _fail(6)
        return owner
    except BaseException:
        if owner is not None:
            owner._dispose()
        raise
    finally:
        if wide:
            _free(wide)


def OpenKeyEx(key, sub_key, reserved=0, access=KEY_READ):
    return OpenKey(key, sub_key, reserved, access)


def CloseKey(hkey, /):
    if isinstance(hkey, HKEYType):
        hkey.Close()
    else:
        handle = _key_handle(hkey, allow_none=True)
        if handle:
            status = _RegCloseKey(handle)
            if status:
                _fail(status)


def _decode_value(data, kind):
    if kind == REG_DWORD or kind == REG_QWORD:
        size = 4 if kind == REG_DWORD else 8
        if not data:
            return 0
        if len(data) < size:
            # Do not read uninitialized bytes of malformed numeric values.
            _fail(_ERROR_INVALID_DATA)
        return int.from_bytes(data[:size], "little")
    if kind in (REG_SZ, REG_EXPAND_SZ, REG_MULTI_SZ):
        # The API does not guarantee a terminator; bound to complete WCHARs.
        text = data[:len(data) & ~1].decode("utf-16-le", "surrogatepass")
        if kind != REG_MULTI_SZ:
            return text.split("\0", 1)[0]
        # Drop one final list terminator, but preserve internal empty elements.
        if text.endswith("\0"):
            text = text[:-1]
        if not text:
            return []
        parts = text.split("\0")
        if text.endswith("\0"):
            parts.pop()
        return parts
    # The CPython REG_BINARY/unknown-value behavior includes zero-byte None.
    return data if data else None


def QueryValueEx(key, value_name, /):
    handle = _key_handle(key)
    wide = _input_wide(value_name)
    try:
        size = _stack_alloc(4)
        kind = _stack_alloc(4)
        _store_i32(size, 0, 0)
        status = _RegQueryValueExW(handle, wide, 0, 0, 0, size)
        if status == _ERROR_MORE_DATA:
            # HKEY_PERFORMANCE_DATA can return an undefined required size.
            capacity = 256
        elif status:
            _fail(status)
        else:
            capacity = max(1, _load_i32(size, 0) & _DWORD_MAX)
        while True:
            buffer = _malloc(capacity)
            if _is_null(buffer):
                raise MemoryError("registry value buffer")
            try:
                _store_i32(size, 0, capacity)
                _store_i32(kind, 0, 0)
                status = _RegQueryValueExW(handle, wide, 0, kind, buffer, size)
                if status == 0:
                    length = _load_i32(size, 0) & _DWORD_MAX
                    if length > capacity:
                        _fail(_ERROR_INVALID_DATA)
                    value_type = _load_i32(kind, 0) & _DWORD_MAX
                    data = _copy_bytes(buffer, length)
                    return _decode_value(data, value_type), value_type
                if status != _ERROR_MORE_DATA:
                    _fail(status)
            finally:
                _free(buffer)
            # A racing value may grow; double the independent buffer, without
            # trusting lpcbData after ERROR_MORE_DATA for performance keys.
            if capacity == _DWORD_MAX:
                raise MemoryError("registry value exceeds Win32 DWORD size")
            capacity = min(_DWORD_MAX, capacity * 2)
    finally:
        if wide:
            _free(wide)


def CreateKey(*args, **kwargs):
    raise NotImplementedError("winreg registry writes are unsupported")


def SetValueEx(*args, **kwargs):
    raise NotImplementedError("winreg registry writes are unsupported")

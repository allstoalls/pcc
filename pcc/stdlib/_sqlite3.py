"""The part of ``sqlite3`` that CPython writes in C (Modules/_sqlite), over the
system's SQLite library, which opens when this module is imported.

A connection's calls of the library take the connection's mutex. While another
thread may use the connection they are made as blocking calls (_clibrary.call):
a thread that waits for the mutex must not hold up the collector, for which the
owner of the mutex may be waiting in a callback.
"""
import sys as _sys

from _clibrary import (
    c_text as _c_text, call as _call, callback as _callback, direct as _direct,
    int_argument as _int_argument, library_function as _library_function, octets as _octets,
    octets_address as _octets_address, open_library as _open_library, signed as _signed,
)
from _pcc_warn import warn as _warn
from _thread import get_ident as _get_ident
from os import fsencode as _fsencode, fspath as _fspath
from pcc.extern import (
    c_double as _c_double, c_int as _c_int, c_int64 as _c_int64, c_obj as _c_obj, c_rawptr as _c_rawptr,
    extern as _extern,
)
from pcc.unsafe import (
    call_c_abi as _call_c_abi, free as _free, int_to_ptr as _int_to_ptr, load_f64 as _load_f64,
    load_i32 as _load_i32, load_i64 as _load_i64, load_i8 as _load_i8, malloc as _malloc,
    memcpy as _memcpy, ptr_to_int as _ptr_to_int, stack_alloc as _stack_alloc, store_i32 as _store_i32,
    store_i64 as _store_i64,
)
from weakref import ref as _ref

# CPython has these functions in C.
__pcc_builtin_functions__ = True

_new_bytes = _extern("py_bytes_new", (_c_rawptr, _c_int64), _c_obj)
_has_buffer = _extern("PyObject_CheckBuffer", (_c_obj,), _c_int)
_int_to_i64 = _extern("py_int_to_i64", (_c_obj, _c_rawptr), _c_int64)
_float_call = _extern("pcc_library_call_float", (_c_int64, _c_int64, _c_int64, _c_double), _c_double)

_library = _open_library((b"/usr/lib/libsqlite3.dylib\0",), (b"libsqlite3.so.0\0",))
if not _library:
    raise ImportError("sqlite3 needs the SQLite library of the system")


def _entry(name):
    """The address of a function of the library, or 0."""
    return _library_function(_library, b"sqlite3_" + name + b"\0")


if _direct(_entry(b"libversion_number")) < 3015002:
    raise ImportError("sqlite3: SQLite 3.15.2 or higher required")
_status = _signed(_call(_entry(b"initialize")))
if _status:
    raise ImportError(_c_text(_direct(_entry(b"errstr"), _status)))
del _status

_aggregate_context = _entry(b"aggregate_context")
_backup_finish = _entry(b"backup_finish")
_backup_init = _entry(b"backup_init")
_backup_pagecount = _entry(b"backup_pagecount")
_backup_remaining = _entry(b"backup_remaining")
_backup_step = _entry(b"backup_step")
_bind_blob = _entry(b"bind_blob")
_bind_double = _entry(b"bind_double")
_bind_int64 = _entry(b"bind_int64")
_bind_null = _entry(b"bind_null")
_bind_parameter_count = _entry(b"bind_parameter_count")
_bind_parameter_name = _entry(b"bind_parameter_name")
_bind_text = _entry(b"bind_text")
_blob_bytes = _entry(b"blob_bytes")
_blob_close = _entry(b"blob_close")
_blob_open = _entry(b"blob_open")
_blob_read = _entry(b"blob_read")
_blob_write = _entry(b"blob_write")
_busy_timeout = _entry(b"busy_timeout")
_changes = _entry(b"changes")
_close_v2 = _entry(b"close_v2")
_column_blob = _entry(b"column_blob")
_column_bytes = _entry(b"column_bytes")
_column_count = _entry(b"column_count")
_column_decltype = _entry(b"column_decltype")
_column_double = _entry(b"column_double")
_column_int64 = _entry(b"column_int64")
_column_name = _entry(b"column_name")
_column_text = _entry(b"column_text")
_column_type = _entry(b"column_type")
_is_complete = _entry(b"complete")
_create_collation_v2 = _entry(b"create_collation_v2")
_create_function_v2 = _entry(b"create_function_v2")
_create_window_function = _entry(b"create_window_function")
_data_count = _entry(b"data_count")
_db_config = _entry(b"db_config")
_db_handle = _entry(b"db_handle")
_deserialize = _entry(b"deserialize")
_enable_load_extension = _entry(b"enable_load_extension")
_errcode = _entry(b"errcode")
_errmsg = _entry(b"errmsg")
_errstr = _entry(b"errstr")
_execute_sql = _entry(b"exec")
_expanded_sql = _entry(b"expanded_sql")
_extended_errcode = _entry(b"extended_errcode")
_finalize = _entry(b"finalize")
_release = _entry(b"free")
_get_autocommit = _entry(b"get_autocommit")
_interrupt = _entry(b"interrupt")
_last_insert_rowid = _entry(b"last_insert_rowid")
_set_limit = _entry(b"limit")
_load_extension = _entry(b"load_extension")
_allocate = _entry(b"malloc64")
_open_v2 = _entry(b"open_v2")
_prepare_v2 = _entry(b"prepare_v2")
_progress_handler = _entry(b"progress_handler")
_reset = _entry(b"reset")
_result_blob = _entry(b"result_blob")
_result_double = _entry(b"result_double")
_result_error = _entry(b"result_error")
_result_error_nomem = _entry(b"result_error_nomem")
_result_error_toobig = _entry(b"result_error_toobig")
_result_int64 = _entry(b"result_int64")
_result_null = _entry(b"result_null")
_result_text = _entry(b"result_text")
_serialize = _entry(b"serialize")
_set_authorizer = _entry(b"set_authorizer")
_pause = _entry(b"sleep")
_step = _entry(b"step")
_stmt_busy = _entry(b"stmt_busy")
_stmt_readonly = _entry(b"stmt_readonly")
_total_changes = _entry(b"total_changes")
_trace_v2 = _entry(b"trace_v2")
_user_data = _entry(b"user_data")
_value_blob = _entry(b"value_blob")
_value_bytes = _entry(b"value_bytes")
_value_double = _entry(b"value_double")
_value_int64 = _entry(b"value_int64")
_value_text = _entry(b"value_text")
_value_type = _entry(b"value_type")


# Result codes, https://www.sqlite.org/c3ref/c_abort_rollback.html
SQLITE_ABORT = 4
SQLITE_AUTH = 23
SQLITE_BUSY = 5
SQLITE_CANTOPEN = 14
SQLITE_CONSTRAINT = 19
SQLITE_CORRUPT = 11
SQLITE_DONE = 101
SQLITE_EMPTY = 16
SQLITE_ERROR = 1
SQLITE_FORMAT = 24
SQLITE_FULL = 13
SQLITE_INTERNAL = 2
SQLITE_INTERRUPT = 9
SQLITE_IOERR = 10
SQLITE_LOCKED = 6
SQLITE_MISMATCH = 20
SQLITE_MISUSE = 21
SQLITE_NOLFS = 22
SQLITE_NOMEM = 7
SQLITE_NOTADB = 26
SQLITE_NOTFOUND = 12
SQLITE_OK = 0
SQLITE_PERM = 3
SQLITE_PROTOCOL = 15
SQLITE_RANGE = 25
SQLITE_READONLY = 8
SQLITE_ROW = 100
SQLITE_SCHEMA = 17
SQLITE_TOOBIG = 18
SQLITE_NOTICE = 27
SQLITE_WARNING = 28
SQLITE_ABORT_ROLLBACK = 516
SQLITE_BUSY_RECOVERY = 261
SQLITE_CANTOPEN_FULLPATH = 782
SQLITE_CANTOPEN_ISDIR = 526
SQLITE_CANTOPEN_NOTEMPDIR = 270
SQLITE_CORRUPT_VTAB = 267
SQLITE_IOERR_ACCESS = 3338
SQLITE_IOERR_BLOCKED = 2826
SQLITE_IOERR_CHECKRESERVEDLOCK = 3594
SQLITE_IOERR_CLOSE = 4106
SQLITE_IOERR_DELETE = 2570
SQLITE_IOERR_DELETE_NOENT = 5898
SQLITE_IOERR_DIR_CLOSE = 4362
SQLITE_IOERR_DIR_FSYNC = 1290
SQLITE_IOERR_FSTAT = 1802
SQLITE_IOERR_FSYNC = 1034
SQLITE_IOERR_LOCK = 3850
SQLITE_IOERR_NOMEM = 3082
SQLITE_IOERR_RDLOCK = 2314
SQLITE_IOERR_READ = 266
SQLITE_IOERR_SEEK = 5642
SQLITE_IOERR_SHMLOCK = 5130
SQLITE_IOERR_SHMMAP = 5386
SQLITE_IOERR_SHMOPEN = 4618
SQLITE_IOERR_SHMSIZE = 4874
SQLITE_IOERR_SHORT_READ = 522
SQLITE_IOERR_TRUNCATE = 1546
SQLITE_IOERR_UNLOCK = 2058
SQLITE_IOERR_WRITE = 778
SQLITE_LOCKED_SHAREDCACHE = 262
SQLITE_READONLY_CANTLOCK = 520
SQLITE_READONLY_RECOVERY = 264
SQLITE_CONSTRAINT_CHECK = 275
SQLITE_CONSTRAINT_COMMITHOOK = 531
SQLITE_CONSTRAINT_FOREIGNKEY = 787
SQLITE_CONSTRAINT_FUNCTION = 1043
SQLITE_CONSTRAINT_NOTNULL = 1299
SQLITE_CONSTRAINT_PRIMARYKEY = 1555
SQLITE_CONSTRAINT_TRIGGER = 1811
SQLITE_CONSTRAINT_UNIQUE = 2067
SQLITE_CONSTRAINT_VTAB = 2323
SQLITE_READONLY_ROLLBACK = 776
SQLITE_IOERR_MMAP = 6154
SQLITE_NOTICE_RECOVER_ROLLBACK = 539
SQLITE_NOTICE_RECOVER_WAL = 283
SQLITE_BUSY_SNAPSHOT = 517
SQLITE_IOERR_GETTEMPPATH = 6410
SQLITE_WARNING_AUTOINDEX = 284
SQLITE_CANTOPEN_CONVPATH = 1038
SQLITE_IOERR_CONVPATH = 6666
SQLITE_CONSTRAINT_ROWID = 2579
SQLITE_READONLY_DBMOVED = 1032
SQLITE_AUTH_USER = 279
SQLITE_IOERR_VNODE = 6922
SQLITE_IOERR_AUTH = 7178
SQLITE_OK_LOAD_PERMANENTLY = 256
SQLITE_IOERR_BEGIN_ATOMIC = 7434
SQLITE_IOERR_COMMIT_ATOMIC = 7690
SQLITE_IOERR_ROLLBACK_ATOMIC = 7946
SQLITE_ERROR_MISSING_COLLSEQ = 257
SQLITE_ERROR_RETRY = 513
SQLITE_READONLY_CANTINIT = 1288
SQLITE_READONLY_DIRECTORY = 1544
SQLITE_CORRUPT_SEQUENCE = 523
SQLITE_LOCKED_VTAB = 518
SQLITE_CANTOPEN_DIRTYWAL = 1294
SQLITE_ERROR_SNAPSHOT = 769
SQLITE_CANTOPEN_SYMLINK = 1550
SQLITE_CONSTRAINT_PINNED = 2835
SQLITE_OK_SYMLINK = 512
SQLITE_BUSY_TIMEOUT = 773
SQLITE_CORRUPT_INDEX = 779
SQLITE_IOERR_DATA = 8202
SQLITE_IOERR_CORRUPTFS = 8458

# Of the first five, PARSE_* are this module's. Then the codes of authorizer
# actions, the categories of limits and the options of a connection.
PARSE_DECLTYPES = 1
PARSE_COLNAMES = 2
SQLITE_DENY = 1
SQLITE_IGNORE = 2
SQLITE_CREATE_INDEX = 1
SQLITE_CREATE_TABLE = 2
SQLITE_CREATE_TEMP_INDEX = 3
SQLITE_CREATE_TEMP_TABLE = 4
SQLITE_CREATE_TEMP_TRIGGER = 5
SQLITE_CREATE_TEMP_VIEW = 6
SQLITE_CREATE_TRIGGER = 7
SQLITE_CREATE_VIEW = 8
SQLITE_DELETE = 9
SQLITE_DROP_INDEX = 10
SQLITE_DROP_TABLE = 11
SQLITE_DROP_TEMP_INDEX = 12
SQLITE_DROP_TEMP_TABLE = 13
SQLITE_DROP_TEMP_TRIGGER = 14
SQLITE_DROP_TEMP_VIEW = 15
SQLITE_DROP_TRIGGER = 16
SQLITE_DROP_VIEW = 17
SQLITE_INSERT = 18
SQLITE_PRAGMA = 19
SQLITE_READ = 20
SQLITE_SELECT = 21
SQLITE_TRANSACTION = 22
SQLITE_UPDATE = 23
SQLITE_ATTACH = 24
SQLITE_DETACH = 25
SQLITE_ALTER_TABLE = 26
SQLITE_REINDEX = 27
SQLITE_ANALYZE = 28
SQLITE_CREATE_VTABLE = 29
SQLITE_DROP_VTABLE = 30
SQLITE_FUNCTION = 31
SQLITE_SAVEPOINT = 32
SQLITE_RECURSIVE = 33
SQLITE_LIMIT_LENGTH = 0
SQLITE_LIMIT_SQL_LENGTH = 1
SQLITE_LIMIT_COLUMN = 2
SQLITE_LIMIT_EXPR_DEPTH = 3
SQLITE_LIMIT_COMPOUND_SELECT = 4
SQLITE_LIMIT_VDBE_OP = 5
SQLITE_LIMIT_FUNCTION_ARG = 6
SQLITE_LIMIT_ATTACHED = 7
SQLITE_LIMIT_LIKE_PATTERN_LENGTH = 8
SQLITE_LIMIT_VARIABLE_NUMBER = 9
SQLITE_LIMIT_TRIGGER_DEPTH = 10
SQLITE_LIMIT_WORKER_THREADS = 11
SQLITE_DBCONFIG_ENABLE_FKEY = 1002
SQLITE_DBCONFIG_ENABLE_TRIGGER = 1003
SQLITE_DBCONFIG_ENABLE_FTS3_TOKENIZER = 1004
SQLITE_DBCONFIG_ENABLE_LOAD_EXTENSION = 1005
SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE = 1006
SQLITE_DBCONFIG_ENABLE_QPSG = 1007
SQLITE_DBCONFIG_TRIGGER_EQP = 1008
SQLITE_DBCONFIG_RESET_DATABASE = 1009
SQLITE_DBCONFIG_DEFENSIVE = 1010
SQLITE_DBCONFIG_WRITABLE_SCHEMA = 1011
SQLITE_DBCONFIG_DQS_DDL = 1014
SQLITE_DBCONFIG_DQS_DML = 1013
SQLITE_DBCONFIG_LEGACY_ALTER_TABLE = 1012
SQLITE_DBCONFIG_ENABLE_VIEW = 1015
SQLITE_DBCONFIG_LEGACY_FILE_FORMAT = 1016
SQLITE_DBCONFIG_TRUSTED_SCHEMA = 1017

LEGACY_TRANSACTION_CONTROL = -1

_ERROR_CODES = ("SQLITE_ABORT", "SQLITE_AUTH", "SQLITE_BUSY", "SQLITE_CANTOPEN", "SQLITE_CONSTRAINT",
    "SQLITE_CORRUPT", "SQLITE_DONE", "SQLITE_EMPTY", "SQLITE_ERROR", "SQLITE_FORMAT", "SQLITE_FULL",
    "SQLITE_INTERNAL", "SQLITE_INTERRUPT", "SQLITE_IOERR", "SQLITE_LOCKED", "SQLITE_MISMATCH",
    "SQLITE_MISUSE", "SQLITE_NOLFS", "SQLITE_NOMEM", "SQLITE_NOTADB", "SQLITE_NOTFOUND", "SQLITE_OK",
    "SQLITE_PERM", "SQLITE_PROTOCOL", "SQLITE_RANGE", "SQLITE_READONLY", "SQLITE_ROW", "SQLITE_SCHEMA",
    "SQLITE_TOOBIG", "SQLITE_NOTICE", "SQLITE_WARNING", "SQLITE_ABORT_ROLLBACK", "SQLITE_BUSY_RECOVERY",
    "SQLITE_CANTOPEN_FULLPATH", "SQLITE_CANTOPEN_ISDIR", "SQLITE_CANTOPEN_NOTEMPDIR",
    "SQLITE_CORRUPT_VTAB", "SQLITE_IOERR_ACCESS", "SQLITE_IOERR_BLOCKED", "SQLITE_IOERR_CHECKRESERVEDLOCK",
    "SQLITE_IOERR_CLOSE", "SQLITE_IOERR_DELETE", "SQLITE_IOERR_DELETE_NOENT", "SQLITE_IOERR_DIR_CLOSE",
    "SQLITE_IOERR_DIR_FSYNC", "SQLITE_IOERR_FSTAT", "SQLITE_IOERR_FSYNC", "SQLITE_IOERR_LOCK",
    "SQLITE_IOERR_NOMEM", "SQLITE_IOERR_RDLOCK", "SQLITE_IOERR_READ", "SQLITE_IOERR_SEEK",
    "SQLITE_IOERR_SHMLOCK", "SQLITE_IOERR_SHMMAP", "SQLITE_IOERR_SHMOPEN", "SQLITE_IOERR_SHMSIZE",
    "SQLITE_IOERR_SHORT_READ", "SQLITE_IOERR_TRUNCATE", "SQLITE_IOERR_UNLOCK", "SQLITE_IOERR_WRITE",
    "SQLITE_LOCKED_SHAREDCACHE", "SQLITE_READONLY_CANTLOCK", "SQLITE_READONLY_RECOVERY",
    "SQLITE_CONSTRAINT_CHECK", "SQLITE_CONSTRAINT_COMMITHOOK", "SQLITE_CONSTRAINT_FOREIGNKEY",
    "SQLITE_CONSTRAINT_FUNCTION", "SQLITE_CONSTRAINT_NOTNULL", "SQLITE_CONSTRAINT_PRIMARYKEY",
    "SQLITE_CONSTRAINT_TRIGGER", "SQLITE_CONSTRAINT_UNIQUE", "SQLITE_CONSTRAINT_VTAB",
    "SQLITE_READONLY_ROLLBACK", "SQLITE_IOERR_MMAP", "SQLITE_NOTICE_RECOVER_ROLLBACK",
    "SQLITE_NOTICE_RECOVER_WAL", "SQLITE_BUSY_SNAPSHOT", "SQLITE_IOERR_GETTEMPPATH",
    "SQLITE_WARNING_AUTOINDEX", "SQLITE_CANTOPEN_CONVPATH", "SQLITE_IOERR_CONVPATH",
    "SQLITE_CONSTRAINT_ROWID", "SQLITE_READONLY_DBMOVED", "SQLITE_AUTH_USER", "SQLITE_IOERR_VNODE",
    "SQLITE_IOERR_AUTH", "SQLITE_OK_LOAD_PERMANENTLY", "SQLITE_IOERR_BEGIN_ATOMIC",
    "SQLITE_IOERR_COMMIT_ATOMIC", "SQLITE_IOERR_ROLLBACK_ATOMIC", "SQLITE_ERROR_MISSING_COLLSEQ",
    "SQLITE_ERROR_RETRY", "SQLITE_READONLY_CANTINIT", "SQLITE_READONLY_DIRECTORY",
    "SQLITE_CORRUPT_SEQUENCE", "SQLITE_LOCKED_VTAB", "SQLITE_CANTOPEN_DIRTYWAL", "SQLITE_ERROR_SNAPSHOT",
    "SQLITE_CANTOPEN_SYMLINK", "SQLITE_CONSTRAINT_PINNED", "SQLITE_OK_SYMLINK", "SQLITE_BUSY_TIMEOUT",
    "SQLITE_CORRUPT_INDEX", "SQLITE_IOERR_DATA", "SQLITE_IOERR_CORRUPTFS")



def _keywords():
    name = _entry(b"keyword_name")
    if not name:
        return ()
    words = []
    storage = _stack_alloc(16)
    for index in range(_signed(_direct(_entry(b"keyword_count")))):
        _direct(name, index, _ptr_to_int(storage), _ptr_to_int(storage) + 8)
        words.append(_new_bytes(_int_to_ptr(_load_i64(storage, 0)), _load_i32(storage, 8)).decode())
    return tuple(words)


SQLITE_KEYWORDS = _keywords()
sqlite_version = _c_text(_direct(_entry(b"libversion")))
# From the modes of the library (single-thread, serialized, multi-thread) to
# the levels of PEP 249.
threadsafety = (0, 3, 1)[_signed(_direct(_entry(b"threadsafe")))]
adapters = {}
converters = {}
_base_type_adapted = False
_callback_tracebacks = False


class Error(Exception):
    __module__ = "sqlite3"


class Warning(Exception):
    __module__ = "sqlite3"


class InterfaceError(Error):
    __module__ = "sqlite3"


class DatabaseError(Error):
    __module__ = "sqlite3"


class InternalError(DatabaseError):
    __module__ = "sqlite3"


class OperationalError(DatabaseError):
    __module__ = "sqlite3"


class ProgrammingError(DatabaseError):
    __module__ = "sqlite3"


class IntegrityError(DatabaseError):
    __module__ = "sqlite3"


class DataError(DatabaseError):
    __module__ = "sqlite3"


class NotSupportedError(DatabaseError):
    __module__ = "sqlite3"


def _error_name(code):
    names = globals()
    for name in _ERROR_CODES:
        if names[name] == code:
            return name
    return "unknown"


def _error(code, extended, text):
    """The exception for a result code, or None for SQLITE_OK."""
    if code == SQLITE_OK:
        return None
    if code == SQLITE_NOMEM:
        return MemoryError()
    if code in (SQLITE_INTERNAL, SQLITE_NOTFOUND):
        kind = InternalError
    elif code in (
            SQLITE_ERROR, SQLITE_PERM, SQLITE_ABORT, SQLITE_BUSY, SQLITE_LOCKED, SQLITE_READONLY,
            SQLITE_INTERRUPT, SQLITE_IOERR, SQLITE_FULL, SQLITE_CANTOPEN, SQLITE_PROTOCOL, SQLITE_EMPTY,
            SQLITE_SCHEMA):
        kind = OperationalError
    elif code == SQLITE_TOOBIG:
        kind = DataError
    elif code in (SQLITE_CONSTRAINT, SQLITE_MISMATCH):
        kind = IntegrityError
    elif code in (SQLITE_MISUSE, SQLITE_RANGE):
        kind = InterfaceError
    else:
        kind = DatabaseError
    error = kind(text)
    error.sqlite_errorcode = extended
    error.sqlite_errorname = _error_name(extended)
    return error


def _code_error(code):
    return _error(code, code, _c_text(_direct(_errstr, code)))


def _database_error(db):
    """The exception for a database's last error, or None."""
    code = _signed(_call(_errcode, db))
    if code == SQLITE_OK:
        return None
    return _error(code, _signed(_call(_extended_errcode, db)), _c_text(_call(_errmsg, db)))


def _raise_database_error(db):
    error = _database_error(db)
    if error is not None:
        raise error


# Arguments.

def _type_name(value):
    cls = type(value)
    if cls.__module__ in ("builtins", "__main__"):
        return cls.__name__
    return cls.__module__ + "." + cls.__name__


def _text_argument(value, what):
    """A string as bytes that end with a null character."""
    if not isinstance(value, str):
        raise TypeError(what + " must be str, not " + ("None" if value is None else type(value).__name__))
    data = value.encode()
    if b"\0" in data:
        raise ValueError("embedded null character")
    return data + b"\0"


def _integer(value):
    """An integer that fits SQLite's 64 bits."""
    overflow = _stack_alloc(4)
    _store_i32(overflow, 0, 0)
    number = _int_to_i64(value, overflow)
    if _load_i32(overflow, 0):
        raise OverflowError("Python int too large to convert to SQLite INTEGER")
    return number


def _unsigned_argument(value, text):
    number = value.__index__() if hasattr(type(value), "__index__") else None
    if number is None:
        raise TypeError("'" + type(value).__name__ + "' object cannot be interpreted as an integer")
    if number < 0:
        raise ValueError("Cannot convert negative int")
    if number > 0xFFFFFFFF:
        raise OverflowError(text)
    return number


def _float_argument(value):
    if not isinstance(value, float) and not hasattr(type(value), "__float__") and not hasattr(type(value), "__index__"):
        raise TypeError("must be real number, not " + type(value).__name__)
    return float(value)


_ISOLATION_LEVELS = ("", "DEFERRED", "IMMEDIATE", "EXCLUSIVE")


def _isolation_argument(value):
    if value is None:
        return None
    if not isinstance(value, str):
        raise TypeError("isolation_level must be str or None")
    if "\0" in value:
        raise ValueError("embedded null character")
    for level in _ISOLATION_LEVELS:
        if str.upper(value) == level:
            return level
    raise ValueError("isolation_level string must be '', 'DEFERRED', 'IMMEDIATE', or 'EXCLUSIVE'")


def _autocommit_argument(value):
    """1, 0 or LEGACY_TRANSACTION_CONTROL."""
    if value is True:
        return 1
    if value is False:
        return 0
    if isinstance(value, int) and value == LEGACY_TRANSACTION_CONTROL:
        return LEGACY_TRANSACTION_CONTROL
    raise ValueError("autocommit must be True, False, or sqlite3.LEGACY_TRANSACTION_CONTROL")


def _copy(data):
    """The address of a copy of bytes, for blocking calls. The caller frees it."""
    size = len(data)
    memory = _malloc(size if size else 1)
    address = _ptr_to_int(memory)
    if not address:
        raise MemoryError()
    _memcpy(memory, _int_to_ptr(_octets_address(data)), size)
    return address


def _release_copy(address):
    _free(_int_to_ptr(address))


def _text(address, size):
    """Strict UTF-8 text of the library."""
    return _new_bytes(_int_to_ptr(address), size).decode() if address else ""


# Statements.

def _start_of_sql(sql):
    """The position of the first character that is no white space or comment, or -1."""
    position = 0
    size = len(sql)
    while position < size:
        character = sql[position]
        if character in b" \t\f\n\r":
            position += 1
        elif sql.startswith(b"--", position):
            position = sql.find(b"\n", position)
            if position < 0:
                return -1
        elif sql.startswith(b"/*", position):
            position = sql.find(b"*/", position + 2)
            if position < 0:
                return -1
            position += 2
        else:
            return position
    return -1


class Statement:
    __module__ = "sqlite3"
    __slots__ = ("_address", "_is_dml")

    def __new__(cls, *args, **kwargs):
        raise TypeError("cannot create 'sqlite3.Statement' instances")

    def __del__(self):
        address = self._address
        self._address = 0
        if address and _signed(_call(_finalize, address)) != SQLITE_OK:
            _unraisable(InternalError("cannot finalize statement"), "Exception ignored in stmt_dealloc()", None)


_Statement = Statement
del Statement


def _new_statement(connection, sql):
    db = connection._db
    data = sql.encode()
    size = len(data)
    if size > _signed(_call(_set_limit, db, SQLITE_LIMIT_SQL_LENGTH, -1)):
        raise DataError("query string is too large")
    if b"\0" in data:
        raise ProgrammingError("the query contains a null character")
    text = _copy(data + b"\0")
    try:
        storage = _stack_alloc(16)
        _store_i64(storage, 0, 0)
        _store_i64(storage, 8, 0)
        if _signed(_call(_prepare_v2, db, text, size + 1, _ptr_to_int(storage), _ptr_to_int(storage) + 8)) != SQLITE_OK:
            _raise_database_error(db)
        statement = object.__new__(_Statement)
        statement._address = _load_i64(storage, 0)
        rest = _load_i64(storage, 8) - text
    finally:
        _release_copy(text)
    if _start_of_sql(data[rest:]) >= 0:
        raise ProgrammingError("You can only execute one statement at a time.")
    start = _start_of_sql(data)
    statement._is_dml = start >= 0 and data[start:start + 7].upper().startswith(
        (b"INSERT", b"UPDATE", b"DELETE", b"REPLACE"))
    return statement


def _reset_statement(statement):
    return _signed(_call(_reset, statement._address)) if statement._address else SQLITE_OK


# Callbacks. The library keeps the key of a function in _functions, and an
# aggregate keeps the key of its instance in _instances.

_functions = {}
_instances = {}
_last_key = 0
# By thread, the exception of a callback that has no way to report it: the
# method that runs the statement raises it.
_pending = {}


def _new_key(table, value):
    global _last_key
    _last_key += 1
    key = _last_key
    table[key] = value
    return key


def _pending_error():
    return _pending.pop(_get_ident(), None) if _pending else None


def _unraisable(error, message, object):
    _sys._report_unraisable(error, message, object)


def _report_callback(function, error):
    if _callback_tracebacks:
        _unraisable(error, "Exception ignored on sqlite3 callback " + repr(function), None)


def _callback_failed(context, function, error, text):
    if isinstance(error, MemoryError):
        _direct(_result_error_nomem, context)
    elif isinstance(error, OverflowError):
        _direct(_result_error_toobig, context)
    else:
        _direct(_result_error, context, _octets_address(text), -1)
    _report_callback(function, error)


def _callback_arguments(count, values):
    arguments = []
    for index in range(_signed(count)):
        value = _load_i64(_int_to_ptr(values), index * 8)
        kind = _signed(_direct(_value_type, value))
        if kind == 1:
            arguments.append(_direct(_value_int64, value))
        elif kind == 2:
            result = _stack_alloc(8)
            _call_c_abi(_int_to_ptr(_value_double), "f64", ("i64",), (value,), result)
            arguments.append(_load_f64(result, 0))
        elif kind == 3:
            text = _direct(_value_text, value)
            arguments.append(_text(text, _signed(_direct(_value_bytes, value))))
        elif kind == 4:
            data = _direct(_value_blob, value)
            arguments.append(_new_bytes(_int_to_ptr(data), _signed(_direct(_value_bytes, value))) if data else b"")
        else:
            arguments.append(None)
    return arguments


def _set_callback_result(context, value):
    if value is None:
        _direct(_result_null, context)
    elif isinstance(value, int):
        _direct(_result_int64, context, _integer(value))
    elif isinstance(value, float):
        number: float = value
        _call_c_abi(_int_to_ptr(_result_double), "void", ("i64", "f64"), (context, number), None)
    elif isinstance(value, str):
        data = value.encode()
        if len(data) > 0x7FFFFFFF:
            raise OverflowError("string is longer than INT_MAX bytes")
        _direct(_result_text, context, _octets_address(data), len(data), -1)
    elif _has_buffer(value):
        data = _octets(value)
        if len(data) > 0x7FFFFFFF:
            raise OverflowError("BLOB longer than INT_MAX bytes")
        _direct(_result_blob, context, _octets_address(data), len(data), -1)
    else:
        raise ProgrammingError(
            "User-defined functions cannot return '" + _type_name(value) + "' values to SQLite")


def _on_function(context, count, values, d, e, f):
    function = _functions[_direct(_user_data, context)]
    try:
        _set_callback_result(context, function(*_callback_arguments(count, values)))
    except BaseException as error:
        _callback_failed(context, function, error, b"user-defined function raised exception\0")
    return 0


def _on_step(context, count, values, d, e, f):
    function = _functions[_direct(_user_data, context)]
    slot = _direct(_aggregate_context, context, 8)
    if not slot:
        _callback_failed(context, function, MemoryError(), b"unable to allocate SQLite aggregate context\0")
        return 0
    key = _load_i64(_int_to_ptr(slot), 0)
    if not key:
        try:
            instance = function()
        except BaseException as error:
            _callback_failed(context, function, error, b"user-defined aggregate's '__init__' method raised error\0")
            return 0
        key = _new_key(_instances, instance)
        _store_i64(_int_to_ptr(slot), 0, key)
    try:
        step = _instances[key].step
    except BaseException as error:
        _callback_failed(context, function, error, b"user-defined aggregate's 'step' method not defined\0")
        return 0
    try:
        arguments = _callback_arguments(count, values)
    except BaseException as error:
        _pending[_get_ident()] = error
        return 0
    try:
        step(*arguments)
    except BaseException as error:
        _callback_failed(context, function, error, b"user-defined aggregate's 'step' method raised error\0")
    return 0


def _on_final(context, b, c, d, e, f):
    slot = _direct(_aggregate_context, context, 0)
    # No row matched, or the class raised an exception.
    if not slot or not _load_i64(_int_to_ptr(slot), 0):
        return 0
    instance = _instances.pop(_load_i64(_int_to_ptr(slot), 0))
    try:
        _set_callback_result(context, instance.finalize())
    except AttributeError as error:
        _callback_failed(context, _functions[_direct(_user_data, context)], error,
                         b"user-defined aggregate's 'finalize' method not defined\0")
    except BaseException as error:
        _callback_failed(context, _functions[_direct(_user_data, context)], error,
                         b"user-defined aggregate's 'finalize' method raised error\0")
    return 0


def _on_value(context, b, c, d, e, f):
    function = _functions[_direct(_user_data, context)]
    instance = _instances[_load_i64(_int_to_ptr(_direct(_aggregate_context, context, 8)), 0)]
    try:
        result = instance.value()
    except AttributeError as error:
        _callback_failed(context, function, error, b"user-defined aggregate's 'value' method not defined\0")
        return 0
    except BaseException as error:
        _callback_failed(context, function, error, b"user-defined aggregate's 'value' method raised error\0")
        return 0
    try:
        _set_callback_result(context, result)
    except BaseException as error:
        _callback_failed(context, function, error,
                         b"unable to set result from user-defined aggregate's 'value' method\0")
    return 0


def _on_inverse(context, count, values, d, e, f):
    function = _functions[_direct(_user_data, context)]
    instance = _instances[_load_i64(_int_to_ptr(_direct(_aggregate_context, context, 8)), 0)]
    try:
        inverse = instance.inverse
    except BaseException as error:
        _callback_failed(context, function, error, b"user-defined aggregate's 'inverse' method not defined\0")
        return 0
    try:
        arguments = _callback_arguments(count, values)
    except BaseException as error:
        _callback_failed(context, function, error,
                         b"unable to build arguments for user-defined aggregate's 'inverse' method\0")
        return 0
    try:
        inverse(*arguments)
    except BaseException as error:
        _callback_failed(context, function, error, b"user-defined aggregate's 'inverse' method raised error\0")
    return 0


def _on_destroy(key, b, c, d, e, f):
    _functions.pop(key, None)
    return 0


def _on_authorizer(key, action, first, second, database, source):
    function = _functions[key]
    try:
        result = function(_signed(action), _c_text(first), _c_text(second), _c_text(database), _c_text(source))
        if isinstance(result, int):
            return _int_argument(result)
    except BaseException as error:
        _report_callback(function, error)
    return SQLITE_DENY


def _on_progress(key, b, c, d, e, f):
    function = _functions[key]
    try:
        return 1 if function() else 0
    except BaseException as error:
        _report_callback(function, error)
    return -1


def _on_trace(kind, key, statement, sql, e, f):
    if kind & 0xFFFFFFFF != 1:  # SQLITE_TRACE_STMT
        return 0
    function = _functions[key]
    try:
        expanded = _direct(_expanded_sql, statement)
        if expanded:
            text = _c_text(expanded)
            _direct(_release, expanded)
        else:
            if _signed(_direct(_errcode, _direct(_db_handle, statement))) == SQLITE_NOMEM:
                _pending[_get_ident()] = MemoryError()
                return 0
            _report_callback(function, DataError("Expanded SQL string exceeds the maximum string length"))
            text = _c_text(sql)
        function(text)
    except BaseException as error:
        _report_callback(function, error)
    return 0


def _on_collation(key, first_size, first, second_size, second, f):
    if _get_ident() in _pending:
        return 0
    try:
        result = _functions[key](_text(first, _signed(first_size)), _text(second, _signed(second_size)))
    except BaseException as error:
        _pending[_get_ident()] = error
        return 0
    if not hasattr(type(result), "__index__"):
        return 0
    result = result.__index__()
    return 1 if result > 0 else -1 if result < 0 else 0


_function_entry = _callback(_on_function)
_step_entry = _callback(_on_step)
_final_entry = _callback(_on_final)
_value_entry = _callback(_on_value)
_inverse_entry = _callback(_on_inverse)
_destroy_entry = _callback(_on_destroy)
_authorizer_entry = _callback(_on_authorizer)
_progress_entry = _callback(_on_progress)
_trace_entry = _callback(_on_trace)
_collation_entry = _callback(_on_collation)


# Connections.

def _no_deletion(name):
    def delete(self):
        raise AttributeError("cannot delete " + name)
    return delete


_missing = object()  # The default of an argument for which None is an error.


class Connection:
    """SQLite database connection object."""

    __module__ = "sqlite3"
    __slots__ = (
        "_db", "_ready", "_detect_types", "_isolation_level", "_autocommit", "_thread", "_statements",
        "_statement_limit", "_blobs", "_row_factory", "_text_factory", "_trace", "_progress", "_authorizer",
    )

    def __new__(cls, *args, **kwargs):
        self = object.__new__(cls)
        self._db = 0
        self._ready = False
        self._autocommit = LEGACY_TRANSACTION_CONTROL
        self._trace = 0
        self._progress = 0
        self._authorizer = 0
        self._row_factory = None
        self._text_factory = None
        return self

    def __init__(self, database, *, timeout=5.0, detect_types=0, isolation_level="", check_same_thread=True,
                 factory=None, cached_statements=128, uri=False, autocommit=LEGACY_TRANSACTION_CONTROL):
        timeout = _float_argument(timeout)
        detect_types = _int_argument(detect_types)
        isolation_level = _isolation_argument(isolation_level)
        cached_statements = _int_argument(cached_statements)
        autocommit = _autocommit_argument(autocommit)
        _sys.audit("sqlite3.connect", database)
        name = _fsencode(_fspath(database))
        if b"\0" in name:
            raise ValueError("embedded null byte")
        if self._ready:
            self._ready = False
            self._statements = {}
            self._disconnect()
        storage = _stack_alloc(8)
        _store_i64(storage, 0, 0)
        text = _copy(name + b"\0")
        # Read and write, create.
        code = _signed(_call(_open_v2, text, _ptr_to_int(storage), 6 | (64 if uri else 0), 0))
        _release_copy(text)
        db = _load_i64(storage, 0)
        if code != SQLITE_OK:
            error = _database_error(db) if db else MemoryError()
            _call(_close_v2, db)
            raise error
        _call(_busy_timeout, db, int(timeout * 1000) & 0xFFFFFFFF)
        self._db = db
        self._detect_types = detect_types
        self._isolation_level = isolation_level
        self._autocommit = autocommit
        self._thread = _get_ident() if check_same_thread else 0
        self._statements = {}
        self._statement_limit = cached_statements
        self._blobs = []
        self._row_factory = None
        self._text_factory = str
        _sys.audit("sqlite3.connect/handle", self)
        self._ready = True
        if autocommit == 0:
            self._run(b"BEGIN\0")

    def _check_thread(self):
        # Without __init__ there is no thread to compare with.
        if self._ready and self._thread and self._thread != _get_ident():
            raise ProgrammingError(
                "SQLite objects created in a thread can only be used in that same thread. The object was "
                "created in thread id " + str(self._thread) + " and this is thread id " + str(_get_ident()) + ".")

    def _check(self):
        if not self._ready:
            raise ProgrammingError("Base Connection.__init__ not called.")
        if not self._db:
            raise ProgrammingError("Cannot operate on a closed database.")

    def _run(self, sql):
        """Run one of this module's own statements."""
        text = _copy(sql)
        storage = _stack_alloc(8)
        code = _signed(_call(_prepare_v2, self._db, text, len(sql), _ptr_to_int(storage), 0))
        _release_copy(text)
        if code == SQLITE_OK:
            _call(_step, _load_i64(storage, 0))
            code = _signed(_call(_finalize, _load_i64(storage, 0)))
        if code != SQLITE_OK:
            _raise_database_error(self._db)

    def _disconnect(self):
        db = self._db
        if not db:
            return
        try:
            if self._autocommit == 0 and not _signed(_direct(_get_autocommit, db)):
                self._run(b"ROLLBACK\0")
        finally:
            self._db = 0
            _call(_close_v2, db)
            self._trace = self._replace(self._trace, None)
            self._progress = self._replace(self._progress, None)
            self._authorizer = self._replace(self._authorizer, None)

    def _replace(self, key, function):
        """The key of a function that takes the place of another one's."""
        _functions.pop(key, None)
        return 0 if function is None else _new_key(_functions, function)

    def __del__(self):
        if not self._db:
            return
        _warn(ResourceWarning, "unclosed database in " + repr(self))
        self._statements = {}
        try:
            self._disconnect()
        except Exception as error:
            _unraisable(error, "Exception ignored while closing database " + repr(self), None)

    def _statement(self, sql):
        """A statement from the cache, or a new one."""
        statements = self._statements
        statement = statements.pop(sql, None)
        if statement is None:
            statement = self(sql)
            if self._statement_limit <= 0:
                return statement
            if len(statements) >= self._statement_limit:
                statements.pop(next(iter(statements)), None)
        statements[sql] = statement
        return statement

    def __call__(self, sql, /):
        self._check_thread()
        self._check()
        if not isinstance(sql, str):
            raise TypeError("argument 1 must be str, not " + type(sql).__name__)
        return _new_statement(self, sql)

    def cursor(self, factory=_missing):
        """Return a cursor for the connection."""
        self._check_thread()
        self._check()
        cursor = Cursor(self) if factory is _missing else factory(self)
        if not issubclass(type(cursor), Cursor):
            raise TypeError("factory must return a cursor, not " + _type_name(cursor))
        if self._row_factory is not None:
            cursor._row_factory = self._row_factory
        return cursor

    def execute(self, sql, parameters=(), /):
        """Executes an SQL statement."""
        _check_sql("execute", sql)
        cursor = Connection.cursor(self)
        cursor._execute(False, sql, parameters)
        return cursor

    def executemany(self, sql, parameters, /):
        """Repeatedly executes an SQL statement."""
        _check_sql("executemany", sql)
        cursor = Connection.cursor(self)
        cursor._execute(True, sql, parameters)
        return cursor

    def executescript(self, sql_script, /):
        """Executes multiple SQL statements at once."""
        cursor = Connection.cursor(self)
        cursor.executescript(sql_script)
        return cursor

    def close(self):
        """Close the database connection.

Any pending transaction is not committed implicitly."""
        self._check_thread()
        if not self._ready:
            raise ProgrammingError("Base Connection.__init__ not called.")
        for reference in self._blobs:
            blob = reference()
            if blob is not None:
                blob._close()
        self._statements = {}
        self._disconnect()

    def commit(self):
        """Commit any pending transaction to the database.

If there is no open transaction, this method is a no-op."""
        self._check_thread()
        self._check()
        if self._autocommit == LEGACY_TRANSACTION_CONTROL:
            if not _signed(_direct(_get_autocommit, self._db)):
                self._run(b"COMMIT\0")
        elif self._autocommit == 0:
            self._run(b"COMMIT\0")
            self._run(b"BEGIN\0")

    def rollback(self):
        """Roll back to the start of any pending transaction.

If there is no open transaction, this method is a no-op."""
        self._check_thread()
        self._check()
        if self._autocommit == LEGACY_TRANSACTION_CONTROL:
            if not _signed(_direct(_get_autocommit, self._db)):
                self._run(b"ROLLBACK\0")
        elif self._autocommit == 0:
            self._run(b"ROLLBACK\0")
            self._run(b"BEGIN\0")

    def __enter__(self):
        """Called when the connection is used as a context manager.

Returns itself as a convenience to the caller."""
        self._check()
        return self

    def __exit__(self, type, value, traceback, /):
        """Called when the connection is used as a context manager.

If there was any exception, a rollback takes place; otherwise we commit."""
        if type is None and value is None and traceback is None:
            try:
                Connection.commit(self)
            except BaseException:
                # Unlock the database.
                Connection.rollback(self)
                raise
        else:
            Connection.rollback(self)
        return False

    def _check_count(self, count, name):
        limit = _signed(_call(_set_limit, self._db, SQLITE_LIMIT_FUNCTION_ARG, -1))
        if count < -1 or count > limit:
            raise ProgrammingError(
                "'" + name + "' must be between -1 and " + str(limit) + ", not " + str(count))

    def _create_function(self, name, count, flags, function, function_entry, step, final):
        """The result code. The library gives back the function's key when it fails."""
        result = _stack_alloc(8)
        _call_c_abi(
            _int_to_ptr(_create_function_v2), "i32", ("ptr", "ptr", "i32", "i32", "i64", "i64", "i64", "i64", "i64"),
            (_int_to_ptr(self._db), _int_to_ptr(_octets_address(name)), count, flags, _new_key(_functions, function),
             function_entry, step, final, _destroy_entry), result)
        return _load_i32(result, 0)

    def create_function(self, name, narg, func, /, *, deterministic=False):
        """Creates a new function."""
        name = _text_argument(name, "create_function() argument 1")
        narg = _int_argument(narg)
        # SQLITE_UTF8, SQLITE_DETERMINISTIC
        flags = 1 | (0x800 if deterministic else 0)
        self._check_thread()
        self._check()
        self._check_count(narg, "narg")
        if self._create_function(name, narg, flags, func, _function_entry, 0, 0) != SQLITE_OK:
            raise OperationalError("Error creating function")

    def create_aggregate(self, name, n_arg, aggregate_class, /):
        """Creates a new aggregate."""
        name = _text_argument(name, "create_aggregate() argument 1")
        n_arg = _int_argument(n_arg)
        self._check_thread()
        self._check()
        self._check_count(n_arg, "n_arg")
        if self._create_function(name, n_arg, 1, aggregate_class, 0, _step_entry, _final_entry) != SQLITE_OK:
            raise OperationalError("Error creating aggregate")

    def create_window_function(self, name, num_params, aggregate_class, /):
        """Creates or redefines an aggregate window function. Non-standard.

  name
    The name of the SQL aggregate window function to be created or
    redefined.
  num_params
    The number of arguments the step and inverse methods takes.
  aggregate_class
    A class with step(), finalize(), value(), and inverse() methods.
    Set to None to clear the window function."""
        name = _text_argument(name, "create_window_function() argument 1")
        num_params = _int_argument(num_params)
        if not _create_window_function:
            raise NotSupportedError("create_window_function() requires SQLite 3.25.0 or higher")
        self._check_thread()
        self._check()
        self._check_count(num_params, "num_params")
        key = step = final = value = inverse = destroy = 0
        if aggregate_class is not None:
            key = _new_key(_functions, aggregate_class)
            step = _step_entry
            final = _final_entry
            value = _value_entry
            inverse = _inverse_entry
            destroy = _destroy_entry
        result = _stack_alloc(8)
        _call_c_abi(
            _int_to_ptr(_create_window_function), "i32",
            ("ptr", "ptr", "i32", "i32", "i64", "i64", "i64", "i64", "i64", "i64"),
            (_int_to_ptr(self._db), _int_to_ptr(_octets_address(name)), num_params, 1, key, step, final, value,
             inverse, destroy), result)
        if _load_i32(result, 0) != SQLITE_OK:
            raise _code_error(_load_i32(result, 0))

    def create_collation(self, name, callback, /):
        """Creates a collation function."""
        name = _text_argument(name, "create_collation() argument 1")
        self._check_thread()
        self._check()
        if callback is not None and not callable(callback):
            raise TypeError("parameter must be callable")
        key = 0 if callback is None else _new_key(_functions, callback)
        code = _signed(_direct(_create_collation_v2, self._db, _octets_address(name), 1, key,
                               _collation_entry if key else 0, _destroy_entry if key else 0))
        if code != SQLITE_OK:
            _functions.pop(key, None)
            _raise_database_error(self._db)

    def set_authorizer(self, authorizer_callback, /):
        """Set authorizer callback."""
        self._check_thread()
        self._check()
        key = self._replace(0, authorizer_callback)
        code = _signed(_call(_set_authorizer, self._db, _authorizer_entry if key else 0, key))
        _functions.pop(self._authorizer, None)
        self._authorizer = key
        if code != SQLITE_OK:
            self._authorizer = self._replace(key, None)
            raise OperationalError("Error setting authorizer callback")

    def set_progress_handler(self, progress_handler, /, n):
        """Set progress handler callback.

  progress_handler
    A callable that takes no arguments.
    If the callable returns non-zero, the current query is terminated,
    and an exception is raised.
  n
    The number of SQLite virtual machine instructions that are
    executed between invocations of 'progress_handler'.

If 'progress_handler' is None or 'n' is 0, the progress handler is
disabled."""
        n = _int_argument(n)
        self._check_thread()
        self._check()
        key = self._replace(0, progress_handler)
        _call(_progress_handler, self._db, n if key else 0, _progress_entry if key else 0, key)
        _functions.pop(self._progress, None)
        self._progress = key

    def set_trace_callback(self, trace_callback, /):
        """Set a trace callback called for each SQL statement (passed as unicode)."""
        self._check_thread()
        self._check()
        key = self._replace(0, trace_callback)
        _call(_trace_v2, self._db, 1, _trace_entry if key else 0, key)
        _functions.pop(self._trace, None)
        self._trace = key

    def interrupt(self):
        """Abort any pending database operation."""
        self._check()
        _direct(_interrupt, self._db)

    def iterdump(self, *, filter=None):
        """Returns iterator to the dump of the database in an SQL text format.

  filter
    An optional LIKE pattern for database objects to dump"""
        self._check()
        from sqlite3.dump import _iterdump
        return _iterdump(self, filter=filter)

    def backup(self, target, *, pages=-1, progress=None, name="main", sleep=0.250):
        """Makes a backup of the database."""
        if not issubclass(type(target), Connection):
            raise TypeError("backup() argument 'target' must be sqlite3.Connection, not " + _type_name(target))
        pages = _int_argument(pages)
        name = _text_argument(name, "backup() argument 'name'")
        pause = int(_float_argument(sleep) * 1000.0)
        self._check_thread()
        self._check()
        target._check()
        if target is self:
            raise ValueError("target cannot be the same connection instance")
        if progress is not None and not callable(progress):
            raise TypeError("progress argument must be a callable")
        if pages == 0:
            pages = -1
        names = _copy(b"main\0" + name)
        backup = _call(_backup_init, target._db, names, self._db, names + 5)
        _release_copy(names)
        if not backup:
            raise _database_error(target._db)
        try:
            code = SQLITE_OK
            while code in (SQLITE_OK, SQLITE_BUSY, SQLITE_LOCKED):
                code = _signed(_call(_backup_step, backup, pages))
                if progress is not None:
                    progress(code, _signed(_direct(_backup_remaining, backup)),
                             _signed(_direct(_backup_pagecount, backup)))
                if code in (SQLITE_BUSY, SQLITE_LOCKED):
                    _call(_pause, pause)
        finally:
            code = _signed(_call(_backup_finish, backup))
        if code != SQLITE_OK:
            _raise_database_error(target._db)

    def blobopen(self, table, column, rowid, /, *, readonly=False, name="main"):
        """Open and return a BLOB object.

  table
    Table name.
  column
    Column name.
  rowid
    Row id.
  readonly
    Open the BLOB without write permissions.
  name
    Database name."""
        table = _text_argument(table, "blobopen() argument 1")
        column = _text_argument(column, "blobopen() argument 2")
        if not isinstance(rowid, int):
            raise TypeError("expected 'int'")
        row = _integer(rowid)
        name = _text_argument(name, "blobopen() argument 'name'")
        self._check_thread()
        self._check()
        storage = _stack_alloc(8)
        names = _copy(name + table + column)
        code = _signed(_call(_blob_open, self._db, names, names + len(name), names + len(name) + len(table), row,
                             0 if readonly else 1, _ptr_to_int(storage)))
        _release_copy(names)
        if code == SQLITE_MISUSE:
            raise _code_error(code)
        if code != SQLITE_OK:
            _raise_database_error(self._db)
        blob = object.__new__(Blob)
        blob._connection = self
        blob._address = _load_i64(storage, 0)
        blob._offset = 0
        self._blobs.append(_ref(blob))
        return blob

    def serialize(self, *, name="main"):
        """Serialize a database into a byte string.

  name
    Which database to serialize.

For an ordinary on-disk database file, the serialization is just a
copy of the disk file.  For an in-memory database or a "temp" database,
the serialization is the same sequence of bytes which would be written
to disk if that database were backed up to disk."""
        text = _copy(_text_argument(name, "serialize() argument 'name'"))
        try:
            self._check_thread()
            self._check()
            storage = _stack_alloc(8)
            shared = True  # SQLITE_SERIALIZE_NOCOPY
            data = _call(_serialize, self._db, text, _ptr_to_int(storage), 1)
            if not data:
                shared = False
                data = _call(_serialize, self._db, text, _ptr_to_int(storage), 0)
        finally:
            _release_copy(text)
        if not data:
            raise OperationalError("unable to serialize '" + name + "'")
        result = _new_bytes(_int_to_ptr(data), _load_i64(storage, 0))
        if not shared:
            _direct(_release, data)
        return result

    def deserialize(self, data, /, *, name="main"):
        """Load a serialized database.

  data
    The serialized database content.
  name
    Which database to reopen with the deserialization.

The deserialize interface causes the database connection to disconnect
from the target database, and then reopen it as an in-memory database
based on the given serialized data.

The deserialize interface will fail with SQLITE_BUSY if the database is
currently in a read transaction or is involved in a backup operation."""
        data = data.encode() if isinstance(data, str) else _octets(data)
        name = _text_argument(name, "deserialize() argument 'name'")
        self._check_thread()
        self._check()
        memory = _direct(_allocate, len(data))
        if not memory:
            raise MemoryError()
        _memcpy(_int_to_ptr(memory), _int_to_ptr(_octets_address(data)), len(data))
        text = _copy(name)
        # The library frees the memory at the end and may let it grow.
        code = _signed(_call(_deserialize, self._db, text, memory, len(data), len(data), 1 | 2))
        _release_copy(text)
        if code != SQLITE_OK:
            _raise_database_error(self._db)

    def setlimit(self, category, limit, /):
        """Set connection run-time limits.

  category
    The limit category to be set.
  limit
    The new limit. If the new limit is a negative number, the limit is
    unchanged.

Attempts to increase a limit above its hard upper bound are silently
truncated to the hard upper bound. Regardless of whether or not the
limit was changed, the prior value of the limit is returned."""
        category = _int_argument(category)
        limit = _int_argument(limit)
        self._check_thread()
        self._check()
        old = _signed(_call(_set_limit, self._db, category, limit))
        if old < 0:
            raise ProgrammingError("'category' is out of bounds")
        return old

    def getlimit(self, category, /):
        """Get connection run-time limits.

  category
    The limit category to be queried."""
        return Connection.setlimit(self, category, -1)

    def _configure(self, op, value):
        self._check_thread()
        self._check()
        if op not in _OPTIONS:
            raise ValueError("unknown config 'op': " + str(op))
        actual = _stack_alloc(8)
        result = _stack_alloc(8)
        address = _ptr_to_int(actual)
        # The variable arguments are the third and fourth here, or the ninth
        # and tenth, where Darwin on ARM expects them.
        _call_c_abi(
            _int_to_ptr(_db_config), "i32",
            ("i64", "i64", "i64", "i64", "i64", "i64", "i64", "i64", "i64", "i64"),
            (self._db, op, value, address, 0, 0, 0, 0, value, address), result)
        if _load_i32(result, 0) != SQLITE_OK:
            _raise_database_error(self._db)
        return _load_i32(actual, 0)

    def setconfig(self, op, enable=True, /):
        """Set a boolean connection configuration option.

  op
    The configuration verb; one of the sqlite3.SQLITE_DBCONFIG codes."""
        enable = 1 if enable else 0
        if self._configure(_int_argument(op), enable) != enable:
            raise OperationalError("Unable to set config")

    def getconfig(self, op, /):
        """Query a boolean connection configuration option.

  op
    The configuration verb; one of the sqlite3.SQLITE_DBCONFIG codes."""
        return self._configure(_int_argument(op), -1) != 0

    @property
    def isolation_level(self):
        self._check()
        return self._isolation_level

    @isolation_level.setter
    def isolation_level(self, value):
        if value is None:
            self._isolation_level = None
            # Commit to be back in autocommit mode.
            Connection.commit(self)
        else:
            self._isolation_level = _isolation_argument(value)

    isolation_level = isolation_level.deleter(_no_deletion("attribute"))

    @property
    def total_changes(self):
        self._check()
        return _signed(_direct(_total_changes, self._db))

    @property
    def in_transaction(self):
        self._check()
        return not _signed(_direct(_get_autocommit, self._db))

    @property
    def autocommit(self):
        self._check_thread()
        self._check()
        if self._autocommit == LEGACY_TRANSACTION_CONTROL:
            return LEGACY_TRANSACTION_CONTROL
        return self._autocommit == 1

    @autocommit.setter
    def autocommit(self, value):
        self._check_thread()
        self._check()
        self._autocommit = _autocommit_argument(value)
        automatic = _signed(_direct(_get_autocommit, self._db))
        if self._autocommit == 1 and not automatic:
            self._run(b"COMMIT\0")
        elif self._autocommit == 0 and automatic:
            self._run(b"BEGIN\0")

    autocommit = autocommit.deleter(_no_deletion("autocommit attribute"))

    @property
    def row_factory(self):
        return self._row_factory

    @row_factory.setter
    def row_factory(self, value):
        self._row_factory = value

    row_factory = row_factory.deleter(_no_deletion("row_factory attribute"))

    @property
    def text_factory(self):
        return self._text_factory

    @text_factory.setter
    def text_factory(self, value):
        self._text_factory = value

    text_factory = text_factory.deleter(_no_deletion("text_factory attribute"))


Connection.Warning = Warning
Connection.Error = Error
Connection.InterfaceError = InterfaceError
Connection.DatabaseError = DatabaseError
Connection.DataError = DataError
Connection.OperationalError = OperationalError
Connection.IntegrityError = IntegrityError
Connection.InternalError = InternalError
Connection.ProgrammingError = ProgrammingError
Connection.NotSupportedError = NotSupportedError

_OPTIONS = (
    SQLITE_DBCONFIG_ENABLE_FKEY, SQLITE_DBCONFIG_ENABLE_TRIGGER, SQLITE_DBCONFIG_ENABLE_FTS3_TOKENIZER,
    SQLITE_DBCONFIG_ENABLE_LOAD_EXTENSION, SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, SQLITE_DBCONFIG_ENABLE_QPSG,
    SQLITE_DBCONFIG_TRIGGER_EQP, SQLITE_DBCONFIG_RESET_DATABASE, SQLITE_DBCONFIG_DEFENSIVE,
    SQLITE_DBCONFIG_WRITABLE_SCHEMA, SQLITE_DBCONFIG_DQS_DDL, SQLITE_DBCONFIG_DQS_DML,
    SQLITE_DBCONFIG_LEGACY_ALTER_TABLE, SQLITE_DBCONFIG_ENABLE_VIEW, SQLITE_DBCONFIG_LEGACY_FILE_FORMAT,
    SQLITE_DBCONFIG_TRUSTED_SCHEMA)


if _load_extension:
    # A library without them, such as the one of macOS, has no methods.
    def _enable_load_extension_method(self, enable, /):
        """Enable dynamic loading of SQLite extension modules."""
        enable = 1 if enable else 0
        _sys.audit("sqlite3.enable_load_extension", self, enable == 1)
        self._check_thread()
        self._check()
        if _signed(_call(_enable_load_extension, self._db, enable)) != SQLITE_OK:
            raise OperationalError("Error enabling load extension")

    def _load_extension_method(self, name, /, *, entrypoint=None):
        """Load SQLite extension module."""
        path = _text_argument(name, "load_extension() argument 1")
        if entrypoint is not None:
            path += _text_argument(entrypoint, "load_extension() argument 'entrypoint'")
        _sys.audit("sqlite3.load_extension", self, name)
        self._check_thread()
        self._check()
        storage = _stack_alloc(8)
        _store_i64(storage, 0, 0)
        text = _copy(path)
        code = _signed(_call(_load_extension, self._db, text,
                             0 if entrypoint is None else text + len(name.encode()) + 1, _ptr_to_int(storage)))
        _release_copy(text)
        if code:
            message = _c_text(_load_i64(storage, 0))
            _direct(_release, _load_i64(storage, 0))
            raise OperationalError(message)

    Connection.enable_load_extension = _enable_load_extension_method
    Connection.load_extension = _load_extension_method


# Cursors and rows.

def _check_sql(name, sql):
    if not isinstance(sql, str):
        raise TypeError(name + "() argument 1 must be str, not " + type(sql).__name__)


_END = object()  # after the last row


class Cursor:
    """SQLite database cursor class."""

    __module__ = "sqlite3"
    __slots__ = (
        "_connection", "_statement", "_converters", "_description", "_lastrowid", "_arraysize", "_closed",
        "_rowcount", "_row_factory", "_locked", "_ready", "__weakref__",
    )

    def __new__(cls, *args, **kwargs):
        self = object.__new__(cls)
        self._connection = None
        self._statement = None
        self._converters = None
        self._description = None
        self._lastrowid = None
        self._arraysize = 1
        self._closed = False
        self._rowcount = -1
        self._row_factory = None
        self._locked = False
        self._ready = False
        return self

    def __init__(self, connection, /):
        if not issubclass(type(connection), Connection):
            raise TypeError("Cursor() argument 1 must be sqlite3.Connection, not " + _type_name(connection))
        self._check_locked()
        self._connection = connection
        self._statement = None
        self._converters = None
        self._description = None
        self._lastrowid = None
        self._arraysize = 1
        self._closed = False
        self._rowcount = -1
        self._row_factory = None
        connection._check_thread()
        self._ready = True

    def __del__(self):
        statement = self._statement
        if statement is not None:
            self._statement = None
            if _reset_statement(statement) != SQLITE_OK:
                _unraisable(InternalError("cannot reset statement"), "Exception ignored in cursor_clear()", None)

    def _check_locked(self):
        if self._locked:
            raise ProgrammingError("Recursive use of cursors not allowed.")

    def _check(self):
        if not self._ready:
            raise ProgrammingError("Base Cursor.__init__ not called.")
        if self._closed:
            raise ProgrammingError("Cannot operate on a closed cursor.")
        self._connection._check_thread()
        self._connection._check()
        self._check_locked()

    def _finish(self):
        """Give the statement back; it can run again."""
        statement = self._statement
        self._statement = None
        if _reset_statement(statement) != SQLITE_OK:
            raise InternalError("cannot reset statement")

    def _execute(self, multiple, sql, parameters):
        self._check()
        connection = self._connection
        self._locked = True
        try:
            rows = iter(parameters if multiple else (parameters,))
            self._description = None
            if self._statement is not None:
                self._finish()
            statement = connection._statement(sql)
            self._statement = statement
            if multiple and _signed(_direct(_stmt_readonly, statement._address)):
                raise ProgrammingError("executemany() can only execute DML statements.")
            if _signed(_direct(_stmt_busy, statement._address)):
                statement = _new_statement(connection, sql)
                self._statement = statement
            if _reset_statement(statement) != SQLITE_OK:
                self._finish()
            self._rowcount = 0 if statement._is_dml else -1
            if (statement._is_dml and connection._autocommit == LEGACY_TRANSACTION_CONTROL
                    and connection._isolation_level is not None
                    and _signed(_direct(_get_autocommit, connection._db))):
                connection._run(b"BEGIN " + connection._isolation_level.encode() + b"\0")
            for row in rows:
                self._bind_row(statement, row)
                code = _signed(_call(_step, statement._address))
                pending = _pending_error()
                if code != SQLITE_DONE and code != SQLITE_ROW:
                    if pending is not None and _callback_tracebacks:
                        _sys.excepthook(type(pending), pending, pending.__traceback__)
                    _raise_database_error(connection._db)
                    return
                if pending is not None:
                    raise pending
                if connection._detect_types:
                    self._find_converters(statement)
                count = _signed(_direct(_column_count, statement._address))
                if count > 0 and self._description is None:
                    description = []
                    for index in range(count):
                        description.append((self._column_name(index), None, None, None, None, None, None))
                    self._description = tuple(description)
                if code == SQLITE_DONE:
                    if statement._is_dml:
                        self._rowcount += _signed(_direct(_changes, connection._db))
                    if _reset_statement(statement) != SQLITE_OK:
                        self._finish()
            if not multiple:
                self._lastrowid = _call(_last_insert_rowid, connection._db)
        except BaseException:
            self._rowcount = -1
            statement = self._statement
            if statement is not None:
                code = _signed(_call(_errcode, connection._db)) if connection._db else SQLITE_OK
                self._statement = None
                if _reset_statement(statement) != SQLITE_OK and code == SQLITE_OK:
                    raise InternalError("cannot reset statement")
            raise
        finally:
            self._locked = False
        if self._statement is not None and not _signed(_direct(_stmt_busy, self._statement._address)):
            self._statement = None

    def _bind_row(self, statement, row):
        """Give a statement one row of parameters."""
        address = statement._address
        needed = _signed(_direct(_bind_parameter_count, address))
        kind = type(row)
        if kind is tuple or kind is list or not isinstance(row, dict) and hasattr(kind, "__getitem__"):
            count = len(row)
            if count != needed:
                raise ProgrammingError(
                    "Incorrect number of bindings supplied. The current statement uses " + str(needed)
                    + ", and there are " + str(count) + " supplied.")
            for index in range(count):
                name = _direct(_bind_parameter_name, address, index + 1)
                if name and _load_i8(_int_to_ptr(name), 0) != 63:  # '?'
                    raise ProgrammingError(
                        "Binding " + str(index + 1) + " ('" + _c_text(name) + "') is a named parameter, but you "
                        "supplied a sequence which requires nameless (qmark) placeholders.")
                self._bind(address, index + 1, row[index])
        elif isinstance(row, dict):
            for index in range(1, needed + 1):
                name = _direct(_bind_parameter_name, address, index)
                if not name:
                    raise ProgrammingError(
                        "Binding " + str(index) + " has no name, but you supplied a dictionary (which has only "
                        "names).")
                name = _c_text(name + 1)
                try:
                    value = row[name]
                except KeyError:
                    raise ProgrammingError(
                        "You did not supply a value for binding parameter :" + name + ".") from None
                self._bind(address, index, value)
        elif needed or not isinstance(row, dict):
            raise ProgrammingError("parameters are of unsupported type")

    def _bind(self, statement, position, value):
        """Bind one parameter, adapted if need be."""
        kind = type(value)
        if _base_type_adapted or not (kind is int or kind is str or kind is float or kind is bytearray):
            value = _adapt(value, PrepareProtocol, value)
        call = _direct if self._connection._thread else _call
        db = self._connection._db
        try:
            if value is None:
                code = call(_bind_null, statement, position)
            elif isinstance(value, int):
                code = call(_bind_int64, statement, position, _integer(value))
            elif isinstance(value, float):
                number: float = value
                _float_call(_bind_double, statement, position, number)
                code = call(_errcode, db)
            elif isinstance(value, str):
                data = value.encode()
                if len(data) > 0x7FFFFFFF:
                    raise OverflowError("string longer than INT_MAX bytes")
                code = self._bind_data(_bind_text, statement, position, data)
            elif _has_buffer(value):
                data = _octets(value)
                if len(data) > 0x7FFFFFFF:
                    raise OverflowError("BLOB longer than INT_MAX bytes")
                code = self._bind_data(_bind_blob, statement, position, data)
            else:
                raise ProgrammingError(
                    "Error binding parameter " + str(position) + ": type '" + _type_name(value)
                    + "' is not supported")
        except Exception:
            _raise_database_error(db)
            raise
        if _signed(code) != SQLITE_OK:
            _raise_database_error(db)

    def _bind_data(self, function, statement, position, data):
        if self._connection._thread:
            return _direct(function, statement, position, _octets_address(data), len(data), -1)
        memory = _copy(data)
        code = _call(function, statement, position, memory, len(data), -1)
        _release_copy(memory)
        return code

    def _column_name(self, index):
        address = _call(_column_name, self._statement._address, index)
        if not address:
            raise MemoryError()
        name = _c_text(address)
        if self._connection._detect_types & PARSE_COLNAMES:
            end = name.find("[")
            if end >= 0:
                if end and name[end - 1] == " ":
                    end -= 1
                name = name[:end]
        return name

    def _find_converters(self, statement):
        """The converter of each column, or None."""
        found = []
        types = self._connection._detect_types
        for index in range(_signed(_direct(_column_count, statement._address))):
            converter = None
            if types & PARSE_COLNAMES:
                name = _c_text(_call(_column_name, statement._address, index))
                start = name.find("[")
                end = name.find("]", start)
                if start >= 0 and end >= 0:
                    converter = converters.get(name[name.rfind("[", 0, end) + 1:end].upper())
            if converter is None and types & PARSE_DECLTYPES:
                name = _c_text(_call(_column_decltype, statement._address, index))
                if name is not None:
                    # The type's name ends at a blank or a parenthesis.
                    converter = converters.get(name.partition(" ")[0].partition("(")[0].upper())
            found.append(converter)
        self._converters = found

    def _row(self, statement):
        """The current row of the statement."""
        connection = self._connection
        call = _direct if connection._thread else _call
        found = self._converters if connection._detect_types else None
        row = []
        for index in range(_signed(_direct(_data_count, statement))):
            converter = None
            if found is not None and index < len(found):
                converter = found[index]
            if converter is not None:
                data = call(_column_blob, statement, index)
                if data:
                    row.append(converter(_new_bytes(
                        _int_to_ptr(data), _signed(call(_column_bytes, statement, index)))))
                else:
                    row.append(None)
                continue
            kind = _signed(call(_column_type, statement, index))
            if kind == 1:
                row.append(call(_column_int64, statement, index))
            elif kind == 3:
                text = call(_column_text, statement, index)
                if not text and _signed(call(_errcode, connection._db)) == SQLITE_NOMEM:
                    raise MemoryError()
                data = _new_bytes(_int_to_ptr(text), _signed(call(_column_bytes, statement, index)))
                factory = connection._text_factory
                if factory is str:
                    try:
                        row.append(data.decode())
                    except UnicodeDecodeError:
                        raise self._undecodable(statement, index, data) from None
                elif factory is bytes:
                    row.append(data)
                else:
                    row.append(factory(data))
            elif kind == 2:
                row.append(_float_call(_column_double, statement, index, 0.0))
            elif kind == 5:
                row.append(None)
            else:
                data = call(_column_blob, statement, index)
                if not data and _signed(call(_errcode, connection._db)) == SQLITE_NOMEM:
                    raise MemoryError()
                size = _signed(call(_column_bytes, statement, index))
                row.append(_new_bytes(_int_to_ptr(data), size) if size else b"")
        return tuple(row)

    def _undecodable(self, statement, index, data):
        name = _call(_column_name, statement, index)
        message = (b"Could not decode to UTF-8 column '" + _c_text(name).encode() + b"' with text '"
                   + data.partition(b"\0")[0] + b"'")
        # The size of CPython's buffer.
        return OperationalError(message[:198].decode("ascii", "replace"))

    def _next(self):
        self._check()
        statement = self._statement
        if statement is None:
            return _END
        self._locked = True  # A converter must not use the cursor.
        try:
            row = self._row(statement._address)
        finally:
            self._locked = False
        code = _signed(_call(_step, statement._address))
        pending = _pending_error()
        if code == SQLITE_DONE:
            if statement._is_dml:
                self._rowcount = _signed(_direct(_changes, self._connection._db))
            self._finish()
        elif code != SQLITE_ROW:
            error = _database_error(self._connection._db)
            self._statement = None
            if _reset_statement(statement) != SQLITE_OK and error is None:
                error = InternalError("cannot reset statement")
            if error is not None:
                raise error
            return _END
        if pending is not None:
            raise pending
        if self._row_factory is not None:
            return self._row_factory(self, row)
        return row

    def __iter__(self):
        return self

    def __next__(self):
        row = self._next()
        if row is _END:
            raise StopIteration
        return row

    def execute(self, sql, parameters=(), /):
        """Executes an SQL statement."""
        _check_sql("execute", sql)
        self._execute(False, sql, parameters)
        return self

    def executemany(self, sql, seq_of_parameters, /):
        """Repeatedly executes an SQL statement."""
        _check_sql("executemany", sql)
        self._execute(True, sql, seq_of_parameters)
        return self

    def executescript(self, sql_script, /):
        """Executes multiple SQL statements at once."""
        script = _text_argument(sql_script, "executescript() argument")
        self._check()
        connection = self._connection
        db = connection._db
        if len(script) - 1 > _signed(_call(_set_limit, db, SQLITE_LIMIT_SQL_LENGTH, -1)):
            raise DataError("query string is too large")
        if connection._autocommit == LEGACY_TRANSACTION_CONTROL and not _signed(_direct(_get_autocommit, db)):
            connection._run(b"COMMIT\0")
        text = _copy(script)
        try:
            storage = _stack_alloc(16)
            position = text
            end = text + len(script)
            while True:
                code = _signed(_call(_prepare_v2, db, position, end - position, _ptr_to_int(storage),
                                     _ptr_to_int(storage) + 8))
                if code == SQLITE_OK:
                    statement = _load_i64(storage, 0)
                    code = SQLITE_ROW
                    while code == SQLITE_ROW:
                        code = _signed(_call(_step, statement))
                    code = _signed(_call(_finalize, statement))
                pending = _pending_error()
                if code != SQLITE_OK:
                    _raise_database_error(db)
                    break
                if pending is not None:
                    raise pending
                position = _load_i64(storage, 8)
                if not _load_i8(_int_to_ptr(position), 0):
                    break
        finally:
            _release_copy(text)
        return self

    def fetchone(self):
        """Fetches one row from the resultset."""
        row = self._next()
        return None if row is _END else row

    def fetchmany(self, size=None):
        """Fetches several rows from the resultset.

  size
    The default value is set by the Cursor.arraysize attribute."""
        size = self._arraysize if size is None else _unsigned_argument(size, "Python int too large for C uint32_t")
        rows = []
        while size > 0:
            row = self._next()
            if row is _END:
                break
            rows.append(row)
            size -= 1
        return rows

    def fetchall(self):
        """Fetches all rows from the resultset."""
        rows = []
        while True:
            row = self._next()
            if row is _END:
                return rows
            rows.append(row)

    def setinputsizes(self, sizes, /):
        """Required by DB-API. Does nothing in sqlite3."""

    def setoutputsize(self, size, column=None, /):
        """Required by DB-API. Does nothing in sqlite3."""

    def close(self):
        """Closes the cursor."""
        self._check_locked()
        if self._connection is None:
            raise ProgrammingError("Base Cursor.__init__ not called.")
        self._connection._check_thread()
        self._connection._check()
        if self._statement is not None:
            self._finish()
        self._closed = True

    @property
    def connection(self):
        return self._connection

    @property
    def description(self):
        return self._description

    @property
    def lastrowid(self):
        return self._lastrowid

    @property
    def rowcount(self):
        return self._rowcount

    @property
    def arraysize(self):
        return self._arraysize

    @arraysize.setter
    def arraysize(self, value):
        self._arraysize = _unsigned_argument(value, "Python int too large to convert to C uint32_t")

    @arraysize.deleter
    def arraysize(self):
        raise AttributeError("attribute 'arraysize' of 'sqlite3.Cursor' objects cannot be deleted")

    @property
    def row_factory(self):
        return self._row_factory

    @row_factory.setter
    def row_factory(self, value):
        self._row_factory = value

    row_factory = row_factory.deleter(_no_deletion("row_factory attribute"))


class Row:
    __module__ = "sqlite3"
    __slots__ = ("_data", "_description")

    def __new__(cls, cursor, data, /):
        if not issubclass(type(cursor), Cursor):
            raise TypeError("Row() argument 1 must be sqlite3.Cursor, not " + _type_name(cursor))
        if not isinstance(data, tuple):
            raise TypeError("Row() argument 2 must be tuple, not " + _type_name(data))
        self = object.__new__(cls)
        self._data = data
        self._description = cursor._description
        return self

    def keys(self):
        """Returns the keys of the row."""
        return [] if self._description is None else [column[0] for column in self._description]

    def __len__(self):
        return len(self._data)

    def __iter__(self):
        return iter(self._data)

    def __getitem__(self, index):
        if isinstance(index, (int, slice)):
            return self._data[index]
        if not isinstance(index, str):
            raise IndexError("Index must be int or string")
        if self._description is None:
            raise IndexError("No item with key " + repr(index))
        position = 0
        lowered = index.lower() if index.isascii() else None
        for column in self._description:
            name = column[0]
            if name == index or lowered is not None and name.isascii() and name.lower() == lowered:
                return self._data[position]
            position += 1
        raise IndexError("No item with that key")

    def __hash__(self):
        return hash(self._description) ^ hash(self._data)

    def __eq__(self, other):
        if not issubclass(type(other), Row):
            return NotImplemented
        return self._description == other._description and self._data == other._data


class Blob:
    __module__ = "sqlite3"
    __slots__ = ("_connection", "_address", "_offset", "__weakref__")

    def __new__(cls, *args, **kwargs):
        raise TypeError("cannot create 'sqlite3.Blob' instances")

    def _close(self):
        address = self._address
        self._address = 0
        if address:
            _call(_blob_close, address)

    def __del__(self):
        self._close()

    def _check(self):
        self._connection._check()
        self._connection._check_thread()
        if not self._address:
            raise ProgrammingError("Cannot operate on a closed blob.")

    def close(self):
        """Close the blob."""
        self._connection._check()
        self._connection._check_thread()
        self._close()

    def __enter__(self):
        """Blob context manager enter."""
        self._check()
        return self

    def __exit__(self, type, val, tb, /):
        """Blob context manager exit."""
        self._check()
        self._close()
        return False

    def _size(self):
        return _signed(_direct(_blob_bytes, self._address))

    def _read(self, length, offset):
        memory = _malloc(length)
        try:
            code = _signed(_call(_blob_read, self._address, _ptr_to_int(memory), length, offset))
            if code != SQLITE_OK:
                raise _code_error(code)
            return _new_bytes(memory, length)
        finally:
            _free(memory)

    def _write(self, data, offset):
        if len(data) > self._size() - offset:
            raise ValueError("data longer than blob length")
        memory = _copy(data)
        code = _signed(_call(_blob_write, self._address, memory, len(data), offset))
        _release_copy(memory)
        if code != SQLITE_OK:
            raise _code_error(code)

    def read(self, length=-1, /):
        """Read data at the current offset position.

  length
    Read length in bytes.

If the end of the blob is reached, the data up to end of file will be
returned.  When length is not specified, or is negative, Blob.read()
will read until the end of the blob."""
        length = _int_argument(length)
        self._check()
        room = self._size() - self._offset
        if length < 0 or length > room:
            length = room
        if length == 0:
            return b""
        data = self._read(length, self._offset)
        self._offset += length
        return data

    def write(self, data, /):
        """Write data at the current offset.

This function cannot change the blob length.  Writing beyond the end of
the blob will result in an exception being raised."""
        data = _octets(data)
        self._check()
        self._write(data, self._offset)
        self._offset += len(data)

    def seek(self, offset, origin=0, /):
        """Set the current access position to offset.

The origin argument defaults to os.SEEK_SET (absolute blob positioning).
Other values for origin are os.SEEK_CUR (seek relative to the current
position) and os.SEEK_END (seek relative to the blob's end)."""
        offset = _int_argument(offset)
        origin = _int_argument(origin)
        self._check()
        size = self._size()
        if origin == 1:
            offset += self._offset
        elif origin == 2:
            offset += size
        elif origin != 0:
            raise ValueError("'origin' should be os.SEEK_SET, os.SEEK_CUR, or os.SEEK_END")
        if offset > 0x7FFFFFFF:
            raise OverflowError("seek offset results in overflow")
        if offset < 0 or offset > size:
            raise ValueError("offset out of blob range")
        self._offset = offset

    def tell(self):
        """Return the current access position for the blob."""
        self._check()
        return self._offset

    def __len__(self):
        self._check()
        return self._size()

    def _index(self, item):
        index = item.__index__()
        if not -0x8000000000000000 <= index <= 0x7FFFFFFFFFFFFFFF:
            raise IndexError("cannot fit '" + type(item).__name__ + "' into an index-sized integer")
        size = self._size()
        if index < 0:
            index += size
        if index < 0 or index >= size:
            raise IndexError("Blob index out of range")
        return index

    __iter__ = None  # A blob has items but is no sequence.

    def __getitem__(self, item):
        self._check()
        if hasattr(type(item), "__index__"):
            return self._read(1, self._index(item))[0]
        if not isinstance(item, slice):
            raise TypeError("Blob indices must be integers")
        start, stop, step = item.indices(self._size())
        count = len(range(start, stop, step))
        if count == 0:
            return b""
        if step < 0:
            raise ValueError("Blob doesn't support slices with a negative step")
        data = self._read(stop - start, start)
        return data if step == 1 else data[::step]

    def __setitem__(self, item, value):
        self._check()
        if hasattr(type(item), "__index__"):
            if not isinstance(value, int):
                raise TypeError("'" + type(value).__name__ + "' object cannot be interpreted as an integer")
            index = self._index(item)
            if value < 0 or value > 255:
                raise ValueError("byte must be in range(0, 256)")
            self._write(bytes((value,)), index)
            return
        if not isinstance(item, slice):
            raise TypeError("Blob indices must be integers")
        start, stop, step = item.indices(self._size())
        count = len(range(start, stop, step))
        value = _octets(value)
        if len(value) != count:
            raise IndexError("Blob slice assignment is wrong size")
        if count == 0:
            return
        if step < 0:
            raise ValueError("Blob doesn't support slices with a negative step")
        if step != 1:
            data = bytearray(self._read(stop - start, start))
            data[::step] = value
            value = bytes(data)
        self._write(value, start)

    def __delitem__(self, item):
        self._check()
        if hasattr(type(item), "__index__"):
            raise TypeError("Blob doesn't support item deletion")
        if isinstance(item, slice):
            raise TypeError("Blob doesn't support slice deletion")
        raise TypeError("Blob indices must be integers")


# Adapters.

class PrepareProtocol:
    """PEP 246 style object adaption protocol type."""

    __module__ = "sqlite3"

    def __init__(self, *args, **kwargs):
        pass


_NOTHING = object()


def _adapt(value, protocol, alternative):
    adapter = adapters.get((type(value), protocol))
    if adapter is not None:
        return adapter(value)
    if type(value) in (bytes, type(None)) and alternative is not _NOTHING and protocol is PrepareProtocol:
        return alternative
    for owner, name, argument in ((protocol, "__adapt__", value), (value, "__conform__", protocol)):
        adapter = getattr(owner, name, None)
        if adapter is not None:
            try:
                adapted = adapter(argument)
            except TypeError:
                continue
            if adapted is not None:
                return adapted
    if alternative is _NOTHING:
        raise ProgrammingError("can't adapt")
    return alternative


def adapt(obj, proto=PrepareProtocol, alt=_NOTHING, /):
    """Adapt given object to given protocol."""
    return _adapt(obj, proto, alt)


def register_adapter(type, adapter, /):
    """Register a function to adapt Python objects to SQLite values."""
    global _base_type_adapted
    if type in (int, float, str, bytearray):
        _base_type_adapted = True
    adapters[type, PrepareProtocol] = adapter


def register_converter(typename, converter, /):
    """Register a function to convert SQLite values to Python objects."""
    if not isinstance(typename, str):
        raise TypeError("register_converter() argument 1 must be str, not " + type(typename).__name__)
    converters[typename.upper()] = converter


def enable_callback_tracebacks(enable, /):
    """Enable or disable callback functions throwing errors to stderr."""
    global _callback_tracebacks
    _callback_tracebacks = _int_argument(enable) != 0


def complete_statement(statement):
    """Checks if a string contains a complete SQL statement."""
    text = _text_argument(statement, "complete_statement() argument 'statement'")
    return _signed(_direct(_is_complete, _octets_address(text))) != 0


def connect(*args, **kwargs):
    """Open a connection to the SQLite database file 'database'.

You can use ":memory:" to open a database connection to a database that
resides in RAM instead of on disk."""
    if len(args) > 1:
        raise TypeError("connect() takes at most 1 positional arguments (" + str(len(args)) + " given)")
    return kwargs.get("factory", Connection)(*args, **kwargs)

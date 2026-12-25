"""Debug module to trace memory blocks allocated by Python."""
# CPython 3.15.3's Modules/_tracemalloc.c and Python/tracemalloc.c over the
# runtime's allocator (pcc/runtime/py/freestanding_memory_trace.py). A trace
# holds every block that the allocator gave the program and the runtime since
# start(): objects, and the storage of lists, dicts and the like. A size is
# the one that was asked for. A traceback has the frames of compiled Python
# functions, those of pcc's own library included. Memory that a system
# library allocates is not counted.
from _thread import allocate_lock as _allocate_lock
from pcc.extern import c_int64, c_obj, c_rawptr, c_void, extern
from pcc.unsafe import free as _free, load_i64 as _load, malloc as _malloc, strlen as _strlen

# CPython has these functions in C.
__pcc_builtin_functions__ = True

_set_hook = extern("pcc_allocator_set_trace", (c_int64,), c_void)
_clear = extern("pcc_memory_trace_clear", (), c_void)
_pause = extern("pcc_memory_trace_pause", (c_int64,), c_void)
_set_limit = extern("pcc_memory_trace_set_limit", (c_int64,), c_void)
_number = extern("pcc_memory_trace_number", (c_int64,), c_int64)
_reset_peak = extern("pcc_memory_trace_reset_peak", (), c_void)
_copy = extern("pcc_memory_trace_copy", (c_rawptr, c_int64), c_int64)
_find = extern("pcc_memory_trace_find", (c_int64,), c_int64)
_stop_world = extern("pcc_stop_the_world", (), c_int64)
_resume_world = extern("pcc_resume_world", (), c_int64)
_new_bytes = extern("py_bytes_new", (c_rawptr, c_int64), c_obj)
_index_value = extern("py_obj_index", (c_obj,), c_obj)
_error_pending = extern("py_err_occurred", (), c_int64)

# Held while the tables are cleared or read.
_lock = _allocate_lock()
_tracing = False
_limit = 1


def is_tracing():
    """Return True if the tracemalloc module is tracing Python memory allocations."""
    return _tracing


def start(nframe=1, /):
    """Start tracing Python memory allocations.

Also set the maximum number of frames stored in the traceback of a
trace to nframe."""
    global _tracing, _limit
    nframe = _index_value(nframe)
    if _error_pending():
        raise
    if not -2147483648 <= nframe <= 2147483647:
        raise OverflowError("Python int too large to convert to C int")
    if nframe < 1 or nframe > 65535:
        raise ValueError("the number of frames must be in range [1; 65535]")
    with _lock:
        if not _tracing:
            _limit = nframe
            _set_limit(nframe)
            _tracing = True
            _stop_world()
            _set_hook(1)
            _resume_world()


def stop():
    """Stop tracing Python memory allocations.

Also clear traces of memory blocks allocated by Python."""
    global _tracing
    with _lock:
        if _tracing:
            _tracing = False
            _stop_world()
            _set_hook(0)
            _resume_world()
            _clear()


def clear_traces():
    """Clear traces of memory blocks allocated by Python."""
    with _lock:
        if _tracing:
            _clear()


def get_traceback_limit():
    """Get the maximum number of frames stored in the traceback of a trace.

By default, a trace of an allocated memory block only stores
the most recent frame: the limit is 1."""
    return _limit


def get_traced_memory():
    """Get the current size and peak size of memory blocks traced by tracemalloc.

Returns a tuple: (current: int, peak: int)."""
    if not _tracing:
        return (0, 0)
    current = _number(0)
    return (current, max(current, _number(1)))


def reset_peak():
    """Set the peak size of memory blocks traced by tracemalloc to the current size.

Do nothing if the tracemalloc module is not tracing memory allocations."""
    if _tracing:
        _reset_peak()


def get_tracemalloc_memory():
    """Get the memory usage in bytes of the tracemalloc module.

This memory is used internally to trace memory allocations."""
    return _number(2)


def _frames(record, names):
    """The ((filename, line), ...) of a traceback record."""
    result = []
    for place in range(record + 32, record + 32 + 16 * _load(record, 24), 16):
        text = _load(_load(place, 0), 24)
        name = names.get(text)
        if name is None:
            name = names[text] = _new_bytes(text, _strlen(text)).decode("utf-8", "replace") if text else "<unknown>"
        result.append((name, _load(place, 8)))
    # A block that no Python function asked for.
    return tuple(result) or (("<unknown>", 0),)


def _get_traces():
    """Get traces of all memory blocks allocated by Python.

Return a list of (size: int, traceback: tuple) tuples.
traceback is a tuple of (filename: str, lineno: int) tuples.

Return an empty list if the tracemalloc module is disabled."""
    result = []
    with _lock:
        if not _tracing:
            return result
        _pause(1)
        try:
            room = _number(3) + 1024
            copied = _malloc(room * 16)
            if not copied:
                raise MemoryError
            names = {}
            known = {}
            for place in range(copied, copied + 16 * _copy(copied, room), 16):
                record = _load(place, 8)
                found = known.get(record)
                if found is None:
                    found = known[record] = (_frames(record, names), max(_load(record, 16), 1))
                result.append((0, _load(place, 0), found[0], found[1]))
            _free(copied)
        finally:
            _pause(0)
    return result


def _get_object_traceback(obj, /):
    """Get the traceback where the Python object obj was allocated.

Return a tuple of (filename: str, lineno: int) tuples.
Return None if the tracemalloc module is disabled or did not
trace the allocation of the object."""
    with _lock:
        if not _tracing:
            return None
        record = _find(id(obj))
        if not record:
            return None
        _pause(1)
        try:
            return _frames(record, {})
        finally:
            _pause(0)

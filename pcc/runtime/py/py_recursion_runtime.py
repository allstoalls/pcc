"""Owned Python recursion accounting for active native function calls.

The shared limit is enforced against thread-local active depth. Frontends must
pair each successful enter with exactly one leave, including exceptional exits.
Suspended generators do not consume active depth; resume activations do.
Runtime substrate functions must not recursively enter this guard themselves.
An entry is also where the main thread runs waiting signal handlers.

The same pair keeps the thread's chain of active Python frames, which
``sys._getframe`` walks. A compiled activation passes a three-word record in
its own native frame: word 0 is the line it is executing, word 1 links the
previous top, word 2 is the static descriptor of the code
(``py_code_object``). The activation itself stores the line, before
a call that can run Python code; 0 is no line yet. Module bodies link a
record with ``py_frame_push``/``py_frame_pop``, which never count toward the
recursion limit. Activations are strictly nested on each thread: a parked
virtual thread has already returned from every resume activation.

A frame of source that the evaluator (_pcc_eval) runs has a record of four
words, from ``py_source_frame_enter``. Its descriptor is
``pcc_source_frame_code``, and word 3 is the evaluator's own frame.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import PYOBJECTHEADER_REFCOUNT_OFFSET

from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_load_i32,
    atomic_store_i32,
    cstr,
    define_global_i32,
    define_global_i64,
    define_global_struct_words,
    define_thread_local_i64_block,
    free,
    global_addr,
    int_to_ptr,
    is_tagged_int,
    load_i64,
    load_ptr,
    malloc,
    null,
    ptr_add,
    ptr_is_null,
    ptr_to_int,
    store_i64,
    store_ptr,
)


py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_signal_poll = extern("py_signal_poll", (), c_int64)

define_global_i32("pcc_py_recursion_limit", 1000)
# What a function entry compares its depth with: the limit, or 0 while a
# signal waits for its Python handler (freestanding_signal_flags).
define_global_i32("pcc_py_recursion_entry_limit", 1000)
# This thread's innermost frame record and its count of active entries.
define_thread_local_i64_block("pcc_py_frame_state", 2)
_STATE_TOP = 0
_STATE_DEPTH = 8

# Frame record words. The descriptor's are py_code_object's CODE_*.
_FRAME_RECORD_LINE = 0
_FRAME_RECORD_BACK = 8
_FRAME_RECORD_DESC = 16
_FRAME_RECORD_STATE = 24  # of a frame of the evaluator
# As wide as the compiler's descriptors, with an empty text for each name.
define_global_i64("pcc_source_frame_name", 0)
define_global_struct_words(
    "pcc_source_frame_code", "pcc_source_frame_name", "pcc_source_frame_name", "pcc_source_frame_name",
    "pcc_source_frame_name", 0, 0, "pcc_source_frame_name", 0, 0, 0, 0, 0, 0, 0, 0, 0)


def _frame_link(state, record, descriptor) -> None:
    store_i64(record, _FRAME_RECORD_LINE, 0)
    store_ptr(record, _FRAME_RECORD_BACK, load_ptr(state, _STATE_TOP))
    store_ptr(record, _FRAME_RECORD_DESC, descriptor)
    store_ptr(state, _STATE_TOP, record)


@c_abi_export("py_frame_top")
def py_frame_top():
    """The innermost active frame record of this thread, or NULL."""
    return load_ptr(global_addr("pcc_py_frame_state"), _STATE_TOP)


@c_abi_export("py_frame_top_address")
def py_frame_top_address():
    """Where this thread keeps its innermost active frame record."""
    return ptr_add(global_addr("pcc_py_frame_state"), _STATE_TOP)


@c_abi_export("py_frame_push")
def py_frame_push(record, descriptor) -> None:
    _frame_link(global_addr("pcc_py_frame_state"), record, descriptor)


@c_abi_export("py_frame_pop")
def py_frame_pop(record) -> None:
    store_ptr(global_addr("pcc_py_frame_state"), _STATE_TOP, load_ptr(record, _FRAME_RECORD_BACK))


@c_abi_export("py_source_frame_enter")
def py_source_frame_enter(state):
    """Link a record for ``state``, a running frame of the evaluator, which
    keeps the object alive and gives the record to py_source_frame_leave.
    NULL with MemoryError."""
    record = malloc(_FRAME_RECORD_STATE + 8)
    if ptr_is_null(record):
        py_raise_owned(py_exc_new(19, null()))  # PY_EXC_MEMORYERROR
        return null()
    store_ptr(record, _FRAME_RECORD_STATE, state)
    _frame_link(global_addr("pcc_py_frame_state"), record, global_addr("pcc_source_frame_code"))
    return record


@c_abi_export("py_source_frame_leave")
def py_source_frame_leave(record) -> None:
    py_frame_pop(record)
    free(record)


@c_abi_export("py_sys_getrecursionlimit")
def py_sys_getrecursionlimit() -> int:
    return atomic_load_i32(global_addr("pcc_py_recursion_limit"), 0, "acquire")


@c_abi_export("py_sys_getrefcount")
def py_sys_getrefcount(value) -> int:
    """The references to ``value``; an immediate int counts as immortal."""
    if is_tagged_int(value):
        return 0xFFFFFFFF
    return load_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET)


@c_abi_export("py_recursion_depth")
def py_recursion_depth() -> int:
    return load_i64(global_addr("pcc_py_frame_state"), _STATE_DEPTH)


@c_abi_export("py_recursion_entry_limit_publish")
def py_recursion_entry_limit_publish() -> None:
    """Let function entries compare with the limit unless a signal waits."""
    entry_limit = global_addr("pcc_py_recursion_entry_limit")
    limit: int = atomic_load_i32(global_addr("pcc_py_recursion_limit"), 0, "acquire")
    atomic_store_i32(entry_limit, 0, limit, "release")
    # A signal that arrived before the store set the entry limit to 0.
    if atomic_load_i32(global_addr("pcc_signal_pending"), 0, "acquire") != 0:
        atomic_store_i32(entry_limit, 0, 0, "release")


def _entry_refused(depth: int) -> int:
    """Run waiting signal handlers; 1 with an exception when entry must fail."""
    if py_signal_poll() != 0:
        return 1
    if depth < atomic_load_i32(global_addr("pcc_py_recursion_limit"), 0, "acquire"):
        return 0
    # 56 is the owned exception ABI's RecursionError code.
    py_raise_owned(py_exc_new(56, cstr("maximum recursion depth exceeded")))
    return 1


@c_abi_export("py_recursion_enter")
def py_recursion_enter(record, descriptor) -> int:
    """Enter one Python activation; a NULL record only counts depth.

    0 with an exception when the entry is refused. Otherwise the address of
    this thread's frame state, which py_recursion_leave takes back: an
    activation enters and leaves on one thread, so only its entry has to
    find the thread-local words."""
    state = global_addr("pcc_py_frame_state")
    depth: int = load_i64(state, _STATE_DEPTH)
    limit: int = atomic_load_i32(global_addr("pcc_py_recursion_entry_limit"), 0, "acquire")
    if depth >= limit:
        if _entry_refused(depth) != 0:
            return 0
    store_i64(state, _STATE_DEPTH, depth + 1)
    if not ptr_is_null(record):
        _frame_link(state, record, descriptor)
    return ptr_to_int(state)


@c_abi_export("py_recursion_leave")
def py_recursion_leave(record, entered: int) -> None:
    if entered == 0:
        return
    state = int_to_ptr(entered)
    if not ptr_is_null(record):
        store_ptr(state, _STATE_TOP, load_ptr(record, _FRAME_RECORD_BACK))
    depth: int = load_i64(state, _STATE_DEPTH)
    if depth <= 0:
        py_raise_owned(py_exc_new(7, cstr("pcc recursion: leave without an active entry")))
        return
    store_i64(state, _STATE_DEPTH, depth - 1)


@c_abi_export("py_sys_setrecursionlimit")
def py_sys_setrecursionlimit(limit: int) -> int:
    """Raw ABI setter; public Python callers also need index conversion."""
    if limit > 2147483647 or limit < -2147483648:
        py_raise_owned(py_exc_new(15, cstr("Python int too large to convert to C int")))
        return 0
    if limit <= 0:
        py_raise_owned(py_exc_new(2, cstr("recursion limit must be greater or equal than 1")))
        return 0
    depth: int = load_i64(global_addr("pcc_py_frame_state"), _STATE_DEPTH)
    if limit <= depth:
        py_raise_owned(py_exc_new(56, cstr("cannot set the recursion limit below the current recursion depth")))
        return 0
    atomic_store_i32(global_addr("pcc_py_recursion_limit"), 0, limit, "release")
    py_recursion_entry_limit_publish()
    return 1

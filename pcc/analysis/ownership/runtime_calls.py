"""Call-site promises of the owned runtime ABI.

Only an owned declaration can publish these attributes. An unrelated module
can define a function with the same name. Optimizers read the attributes of
the actual declaration and never infer them from a symbol name.

No implicit poll, an explicit entry poll, reference ownership and the
memory/unwind contract are independent. In particular, nounwind says
nothing about the Python exception slot.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RuntimeCall:
    attributes: frozenset[str] = frozenset()
    ownership: str = "unknown"
    no_safepoint: bool = False
    entry_poll: bool = False


_UNKNOWN = RuntimeCall()
_READ = frozenset({"readonly", "willreturn", "nounwind"})
_QUERY = RuntimeCall(_READ, "none")
_BORROW = RuntimeCall(_READ, "borrow")
_CALLS = {
    # The singleton pointers are loaded from runtime globals.
    "py_bool_from_bit": _BORROW,
    "py_str_utf8": _BORROW,
    "py_tuple_len": RuntimeCall(_READ, "none", no_safepoint=True),
    "py_dict_len": _QUERY,
    "py_current_exception": _BORROW,
    "py_err_occurred": _QUERY,
    "py_gc_is_enabled": _QUERY,
    "py_gc_is_tracked": _QUERY,
    "py_gc_is_finalized": _QUERY,
    "py_gc_get_threshold": _QUERY,
    "pcc_threads_enabled": _QUERY,
    "pcc_refcount_strategy": _QUERY,
    "py_incref": RuntimeCall(ownership="retain"),
    "py_decref": RuntimeCall(ownership="release"),
    # Entry polls are part of the root readers' contract. A bounded leaf
    # must pass the frontend's independent definition check.
    "pcc_gc_load_ptr": RuntimeCall(ownership="borrow", entry_poll=True),
    "pcc_gc_load_borrowed_ptr": RuntimeCall(ownership="borrow", entry_poll=True),
    "pcc_worker_cpu_sampler_handler": RuntimeCall(no_safepoint=True),
    # Each can do observable work even when the result has no users.
    "py_gc_get_count": RuntimeCall(ownership="none"),  # flushes pending counts
    "py_set_len": RuntimeCall(ownership="none"),  # acquire load
    "py_list_len": RuntimeCall(ownership="none"),  # may enter a native frame
    "py_str_byte_len": RuntimeCall(ownership="none"),  # subclass payload lookup
}


def runtime_call(name: str) -> RuntimeCall:
    """Return the proven facts for one owned runtime call."""
    return _CALLS.get(name, _UNKNOWN)


# Project the same records once for the hot declaration and poll lookups.
RUNTIME_FUNCTION_ATTRS = {name: call.attributes for name, call in _CALLS.items() if call.attributes}
NO_SAFEPOINT_RUNTIME_FUNCTIONS = frozenset([name for name, call in _CALLS.items() if call.no_safepoint])
ENTRY_POLL_RUNTIME_FUNCTIONS = frozenset([name for name, call in _CALLS.items() if call.entry_poll])

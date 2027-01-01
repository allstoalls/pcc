"""What `library/unwind` takes from a system's unwinder, on the frame walker that all languages share.

`__pcc_unwind` goes to the next landing, or returns if no frame takes the panic: at the end of the stack, or at a
function that no panic can leave.
"""
from __future__ import annotations

import functools

_SOURCE = """
#include <stdlib.h>
void __pcc_unwind(void *exception, void *frame_pointer);

struct exception {
    unsigned long long class;
    void (*cleanup)(int reason, struct exception *);
};

int _Unwind_RaiseException(struct exception *raised) {
    __pcc_unwind(raised, __builtin_pcc_frame());
    return 5;  // _URC_END_OF_STACK
}

void _Unwind_Resume(struct exception *raised) {
    __pcc_unwind(raised, __builtin_pcc_frame());
    abort();
}

void _Unwind_DeleteException(struct exception *raised) {
    if (raised->cleanup) raised->cleanup(1, raised);  // _URC_FOREIGN_EXCEPTION_CAUGHT
}
"""


@functools.lru_cache(maxsize=None)
def support_object(triple):
    """The object that a program or a library with Rust code needs once."""
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.c.evaluator.c_evaluator import compile_support_unit
    from pcc.ir import unwinding

    text = compile_support_unit("rust_unwinding.c", _SOURCE + unwinding.source(triple), triple)[1]
    return emit_owned_object(text, triple)

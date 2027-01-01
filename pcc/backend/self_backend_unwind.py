"""Where an exception enters a function: marks in the code after a call.

`void llvm.pcc.unwind.site(i32 n)` stands before a call that can throw. With
n = 0 the exception passes through this function. With n = -1 it terminates the
program, and the call stays a call of this function. Any other n names a landing:
`ptr llvm.pcc.unwind.landing(i32 n)` stands after the call. Its result is null,
unless the unwinder entered the function here: then it is the exception.

The first instructions at the return address of the call tell the unwinder
what to do:

* landing: a branch that is never taken, to the entry point.
  AArch64 `cbnz xzr, entry`; x86-64 `test esp, esp` and `je entry`.
* pass: AArch64 `nop`; x86-64 `test esp, esp` and `nop`.
* anything else: the call cannot throw, so the program terminates.

The marks need no table, no registration and no linker support, and a weak
function always comes with its own marks. The branch also makes the entry
point a normal block for every pass over the emitted text.

The unwinder walks the frame records, so it restores the frame pointer and no
other register. A function with a landing therefore saves every callee-saved
register in its prologue and keeps no value in one. The entry point recomputes
the stack pointer from the frame pointer.

`void llvm.pcc.unwind.line(i32 n)` stands before a call, too. The next
instruction, after the mark of a site if there is one, then has the line of
the call for those who print the frames: AArch64 `movz xzr, n`. Lines over
65535 count as 65535, and other machines leave the number out.

`void llvm.pcc.unwind.enter(ptr frame, ptr entry, ptr exception)` ends the
walk: it jumps to an entry point in the function with that frame record.
"""
from . import BackendUnavailable
from .self_backend_kernel import IndexedFunctionKernel

PREFIX = "llvm.pcc.unwind."
SITE, LANDING, ENTER = PREFIX + "site", PREFIX + "landing", PREFIX + "enter"
LINE = PREFIX + "line"


def has_landing(kernel: IndexedFunctionKernel):
    """Whether the unwinder can enter this function."""
    return LANDING in kernel.call_texts


def site_number(callee, args):
    text = args[0][1] if len(args) == 1 else ""
    if text == "-1":
        return -1
    if not text.isdigit():
        raise BackendUnavailable(callee + " needs one constant site number")
    return int(text)


# The x86-64 spelling; AArch64 local labels have no dot.
ENTRY_PREFIX = ".Lpcc_unwind_"


def entry_label(function_symbol, number, local="L"):
    return local + "pcc_unwind_" + function_symbol + "_" + str(number)


def begin_site(func, callee, args, function_symbol, local="L"):
    """The next call of `func` gets the mark of this site."""
    number = site_number(callee, args)
    if number < 0:
        func.unwind_mark = ""
    else:
        func.unwind_mark = entry_label(function_symbol, number, local) if number else "pass"


def take_mark(func):
    """The entry label for the call just emitted, "pass", or "" without a site."""
    mark = func.unwind_mark
    func.unwind_mark = ""
    return mark


def line_number(callee, args):
    text = args[0][1] if len(args) == 1 else ""
    if not text.isdigit():
        raise BackendUnavailable(callee + " needs one constant line number")
    return min(int(text), 65535)


def require_enter_operands(args):
    if len(args) != 3 or any(not value_type.is_ptr for value_type, _value in args):
        raise BackendUnavailable("the unwinder needs a frame, an entry point and an exception")

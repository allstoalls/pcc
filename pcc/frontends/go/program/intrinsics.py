"""Functions without a body in Go that the compiler writes itself, and some whose instruction is better than their body.

Each gets the writer, the values of the arguments, the type of the function, and the expression of the call or None.
One thread at a time runs goroutines, and it changes only in system calls, so an atomic operation is a plain one:
nothing else runs between its two halves.
"""
from __future__ import annotations

from .values import scalars

INTRINSICS = {}


def intrinsic(*names):
    def keep(function):
        for name in names:
            INTRINSICS[name] = function
        return function
    return keep


# Atomic operations

def _load(writer, values, type, call):
    return [writer.read(values[0][0], type.results[0])]


def _store(writer, values, type, call):
    writer.write(values[0][0], type.parameters[1], values[1])
    return []


def _exchange(writer, values, type, call):
    old = writer.read(values[0][0], type.results[0])
    writer.write(values[0][0], type.parameters[1], values[1])
    return [old]


def _compare_and_exchange(writer, values, type, call):
    address, (old,), (new,) = values[0][0], values[1], values[2]
    found = writer.read_part(address, old[0])
    same = writer.give("i1", "icmp eq " + old[0] + " " + found[1] + ", " + old[1])
    chosen = writer.choice(same, new, found)
    if new[0] == "ptr" and writer.counts(address, type.parameters[2]):
        writer.write_pointer(address, chosen)
    else:
        writer.write_part(address, chosen)
    return [[same]]


def _update(name, before=False):
    def write(writer, values, type, call):
        address, (change,) = values[0][0], values[1]
        old = writer.read_part(address, change[0])
        new = writer.give(change[0], name + " " + change[0] + " " + old[1] + ", " + change[1])
        writer.write_part(address, new)
        return [[old if before else new]] if type.results else []
    return write


_ATOMIC, _SYNC = "internal/runtime/atomic.", "sync/atomic."
for _name in """Load Load8 Load64 LoadAcq LoadAcq64 LoadAcquintptr Loadp Loaduint Loaduintptr Loadint32
Loadint64""".split():
    INTRINSICS[_ATOMIC + _name] = _load
for _name in """Store Store8 Store64 StoreRel StoreRel64 StoreReluintptr Storeuintptr Storeint32 Storeint64 StorepNoWB
storePointer""".split():
    INTRINSICS[_ATOMIC + _name] = _store
for _name in "Xchg Xchg8 Xchg64 Xchgint32 Xchgint64 Xchguintptr".split():
    INTRINSICS[_ATOMIC + _name] = _exchange
for _name in "Cas Cas64 CasRel Casint32 Casint64 Casuintptr Casp1 casPointer".split():
    INTRINSICS[_ATOMIC + _name] = _compare_and_exchange
for _name in "Xadd Xadd64 Xaddint32 Xaddint64 Xadduintptr".split():
    INTRINSICS[_ATOMIC + _name] = _update("add")
for _name in "And8 And".split():
    INTRINSICS[_ATOMIC + _name] = _update("and")
for _name in "Or8 Or".split():
    INTRINSICS[_ATOMIC + _name] = _update("or")
for _name in "And32 And64 Anduintptr".split():
    INTRINSICS[_ATOMIC + _name] = _update("and", True)
for _name in "Or32 Or64 Oruintptr".split():
    INTRINSICS[_ATOMIC + _name] = _update("or", True)
for _name in "Int32 Int64 Uint32 Uint64 Uintptr Pointer".split():
    INTRINSICS[_SYNC + "Load" + _name] = _load
    INTRINSICS[_SYNC + "Store" + _name] = _store
    INTRINSICS[_SYNC + "Swap" + _name] = _exchange
    INTRINSICS[_SYNC + "CompareAndSwap" + _name] = _compare_and_exchange
    INTRINSICS[_SYNC + "Add" + _name] = _update("add")
    INTRINSICS[_SYNC + "And" + _name] = _update("and", True)
    INTRINSICS[_SYNC + "Or" + _name] = _update("or", True)


# Numbers

def _float_unary(name):
    def write(writer, values, type, call):
        (part,) = values[0]
        end = ".f64" if part[0] == "double" else ".f32"
        return [[writer.library(part[0], "llvm." + name + end, part)]]
    return write


for _name, _own in {"Sqrt": "sqrt", "sqrt": "sqrt", "Abs": "fabs", "Floor": "floor", "Ceil": "ceil",
                    "Trunc": "trunc", "archFloor": "floor", "archCeil": "ceil", "archTrunc": "trunc"}.items():
    INTRINSICS["math." + _name] = _float_unary(_own)


@intrinsic("math.Copysign")
def _copysign(writer, values, type, call):
    return [[writer.library("double", "llvm.copysign.f64", values[0][0], values[1][0])]]


@intrinsic("math.Float64bits")
def _float64bits(writer, values, type, call):
    return [[writer.give("i64", "bitcast double " + values[0][0][1] + " to i64")]]


@intrinsic("math.Float64frombits")
def _float64frombits(writer, values, type, call):
    return [[writer.give("double", "bitcast i64 " + values[0][0][1] + " to double")]]


@intrinsic("math.Float32bits")
def _float32bits(writer, values, type, call):
    return [[writer.give("i32", "bitcast float " + values[0][0][1] + " to i32")]]


@intrinsic("math.Float32frombits")
def _float32frombits(writer, values, type, call):
    return [[writer.give("float", "bitcast i32 " + values[0][0][1] + " to float")]]


def _count_bits(name, left=False):
    def write(writer, values, type, call):
        (part,) = values[0]
        more = [("i1", "false")] if name != "ctpop" else []
        found = writer.library(part[0], "llvm." + name + "." + part[0], part, *more)
        found = writer.integer(found, False, "i64")
        if left:
            found = writer.give("i64", "sub i64 " + part[0][1:] + ", " + found[1])
        return [[found]]
    return write


for _package, _words in {"math/bits.": ("", "64", "32", "16", "8"), "internal/runtime/sys.": ("64", "32", "8")}.items():
    for _size in _words:
        INTRINSICS[_package + "TrailingZeros" + _size] = _count_bits("cttz")
        INTRINSICS[_package + "Len" + _size] = _count_bits("ctlz", True)
        INTRINSICS[_package + "LeadingZeros" + _size] = _count_bits("ctlz")
        INTRINSICS[_package + "OnesCount" + _size] = _count_bits("ctpop")


def _reverse_bytes(writer, values, type, call):
    (part,) = values[0]
    return [[writer.library(part[0], "llvm.bswap." + part[0], part)]]


for _name in ("math/bits.ReverseBytes", "math/bits.ReverseBytes64", "math/bits.ReverseBytes32",
              "math/bits.ReverseBytes16", "internal/runtime/sys.Bswap64", "internal/runtime/sys.Bswap32"):
    INTRINSICS[_name] = _reverse_bytes


@intrinsic("math/bits.RotateLeft", "math/bits.RotateLeft64", "math/bits.RotateLeft32")
def _rotate(writer, values, type, call):
    (part,), (count,) = values
    return [[writer.library(part[0], "llvm.fshl." + part[0], part, part, writer.cut(count, part[0]))]]


@intrinsic("math/bits.Mul64", "math/bits.Mul", "internal/runtime/math.Mul64")
def _multiply(writer, values, type, call):
    wide = [writer.give("i128", "zext i64 " + value[0][1] + " to i128") for value in values]
    product = writer.give("i128", "mul i128 " + wide[0][1] + ", " + wide[1][1])
    high = writer.give("i128", "lshr i128 " + product[1] + ", 64")
    return [[writer.give("i64", "trunc i128 " + high[1] + " to i64")],
            [writer.give("i64", "trunc i128 " + product[1] + " to i64")]]


# The machine

@intrinsic("internal/abi.FuncPCABI0", "internal/abi.FuncPCABIInternal")
def _code_address(writer, values, type, call):
    """The address of the code of a function, which the call names or has as a value."""
    given = writer.passed[0] if call is not None and writer.passed else None
    while given is not None and given.op in ("interface", "same", "variable"):
        given = given.x
    if given is not None and given.op == "function":
        code = "ptr", writer.code_of(given.x)
    else:
        code = writer.read_part(writer.read_part(values[0][1], "ptr"), "ptr")
    return [[writer.give("i64", "ptrtoint ptr " + code[1] + " to i64")]]


@intrinsic("internal/abi.NoEscape", "internal/abi.Escape")
def _same(writer, values, type, call):
    return [values[0]]


@intrinsic("runtime.framepointer")
def _frame(writer, values, type, call):
    return [[writer.library("ptr", "llvm.frameaddress.p0", ("i32", "0"))]]


@intrinsic("runtime.landed")
def _landed(writer, values, type, call):
    """`landed(record)` fills the record for `enter`. It answers again, with true, when somebody enters there."""
    writer.library("void", "llvm.pcc.unwind.site", ("i32", "1"))
    writer.runtime("enterdefer", values[0])
    entered = writer.library("ptr", "llvm.pcc.unwind.landing", ("i32", "1"))
    return [[writer.give("i1", "icmp ne ptr " + entered[1] + ", null")]]


@intrinsic("runtime.enter")
def _enter(writer, values, type, call):
    """Go on where a record says."""
    frame, entry = writer.read_part(values[0][0], "ptr"), writer.read_part(writer.add(values[0][0], 8), "ptr")
    writer.library("void", "llvm.pcc.unwind.enter", frame, entry, ("ptr", "inttoptr (i64 1 to ptr)"))
    return []


@intrinsic("runtime.callonstack")
def _call_on_stack(writer, values, type, call):
    """Run a function at the top of other memory. It does not return."""
    writer.library("void", "llvm.stackrestore", writer.give("ptr", "inttoptr i64 " + values[0][0][1] + " to ptr"))
    code = writer.read_part(values[1][0], "ptr")
    writer.emit("call void " + code[1] + "(ptr " + values[1][0][1] + ")")
    return []


@intrinsic("runtime.callfunction")
def _call_function(writer, values, type, call):
    """Call code of C with nine words. `variadic` is the word that a function with `...` finds on the stack."""
    words = [value[0] for value in values[1:10]]
    code = writer.give("ptr", "inttoptr i64 " + values[0][0][1] + " to ptr")
    last = values[10][0]
    text = ", ".join("i64 " + word[1] for word in words[:8]) + ", i64 " + last[1]
    return [[writer.give("i64", "call i64 " + code[1] + "(" + text + ")")]]


@intrinsic("runtime.calladapter", "reflect.calladapter")
def _call_adapter(writer, values, type, call):
    """`calladapter(adapter, code, context, memory)` for `reflect`; see `descriptors`."""
    writer.emit("call void " + values[0][0][1] + "(ptr " + values[1][0][1] + ", ptr " + values[2][0][1] + ", ptr "
                + values[3][0][1] + ")")
    return []


@intrinsic("reflect.anycalls")
def _any_calls(writer, values, type, call):
    from .descriptors import any_calls
    return [[any_calls(writer)]]


@intrinsic("reflect.anystubs")
def _any_stubs(writer, values, type, call):
    from .descriptors import any_stubs
    return [[any_stubs(writer)]]


@intrinsic("reflect.callblock")
def _call_block(writer, values, type, call):
    """`callblock(function, code, block)`: call one of the functions of `anycalls`."""
    writer.emit("call void " + values[0][0][1] + "(ptr " + values[1][0][1] + ", ptr " + values[2][0][1] + ")")
    return []


def _nothing(writer, values, type, call):
    return [writer.nothing(one) for one in type.results]


for _name in ("internal/runtime/sys.Prefetch", "internal/runtime/sys.PrefetchStreamed",
              "internal/runtime/sys.EnableDIT", "internal/runtime/sys.DisableDIT",
              "internal/runtime/sys.DITEnabled"):
    INTRINSICS[_name] = _nothing


@intrinsic("crypto/internal/constanttime.boolToUint8")
def _bool_to_number(writer, values, type, call):
    return [[writer.give("i8", "zext i1 " + values[0][0][1] + " to i8")]]


@intrinsic("internal/runtime/sys.GetCallerPC")
def _caller(writer, values, type, call):
    frame = writer.library("ptr", "llvm.frameaddress.p0", ("i32", "0"))
    return [[writer.read_part(writer.add(frame, 8), "i64")]]


@intrinsic("internal/runtime/sys.GetCallerSP")
def _callers_stack(writer, values, type, call):
    frame = writer.add(writer.library("ptr", "llvm.frameaddress.p0", ("i32", "0")), 16)
    return [[writer.give("i64", "ptrtoint ptr " + frame[1] + " to i64")]]


@intrinsic("runtime.claim")
def _claim(writer, values, type, call):
    """The one comparison and exchange that other threads see: see `pcc_thread.go`."""
    (address,), (old,), (new,) = values
    found = writer.give("{ i32, i1 }", "cmpxchg ptr " + address[1] + ", i32 " + old[1] + ", i32 " + new[1]
                        + " seq_cst seq_cst")
    return [[writer.give("i1", "extractvalue { i32, i1 } " + found[1] + ", 1")]]


@intrinsic("runtime.stackpointer")
def _stack_pointer(writer, values, type, call):
    found = writer.library("ptr", "llvm.stacksave")
    return [[writer.give("i64", "ptrtoint ptr " + found[1] + " to i64")]]


def _native(symbol):
    """A function of the runtime that pcc's languages share, whose parameters are words."""
    def write(writer, values, type, call):
        found = writer.library(scalars(type.results[0])[0][0] if type.results else "void", symbol,
                               *[part for value in values for part in value])
        return [[found]] if type.results else []
    return write


for _name, _own in {"deferredalloc": "pcc_rt_deferred_alloc", "deferredowner": "pcc_rt_deferred_owner",
                    "deferredcount": "pcc_rt_deferred_count", "deferredwatch": "pcc_rt_deferred_watch",
                    "deferrednotice": "pcc_rt_deferred_on_notice", "deferredsettle": "pcc_rt_deferred_settle",
                    "sharedthread": "pcc_current_thread_id", "sharedrest": "pcc_thread_blocking_enter",
                    "sharedback": "pcc_thread_blocking_leave"}.items():
    INTRINSICS["runtime." + _name] = _native(_own)


def _table(name):
    def write(writer, values, type, call):
        return [[("ptr", writer.module.external(name))]]
    return write


for _name, _own in {"initialtable": "initial.go", "mainfunction": "main.go", "nametable": "names.go",
                    "typetable": "types.go", "codetable": "code.go", "linktable": "links.go", "itabtable": "tables.go",
                    "functiontable": "functions.go", "deferredframes": "pcc_deferred_frames",
                    "deferredframesend": "pcc_deferred_frames_end", "deferredbytes": "pcc_deferred_allocated",
                    "deferredbytesfreed": "pcc_deferred_freed", "deferredobjects": "pcc_deferred_objects",
                    "deferredobjectsfreed": "pcc_deferred_objects_freed"}.items():
    INTRINSICS["runtime." + _name] = _table(_own)


@intrinsic("internal/runtime/sys.GetClosurePtr")
def _closure(writer, values, type, call):
    """Only functions that another function's code runs as a closure ask for it."""
    writer.wants_context = True
    return [[writer.give("i64", "ptrtoint ptr %context to i64")]]

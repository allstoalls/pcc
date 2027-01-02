"""Local Rust String values with an explicit PCC allocation and drop.

Only owned local values, moves between them and non-retaining methods are
admitted. A pointer to an allocation descriptor never crosses the function
boundary or becomes a shared str reference.
"""
from pcc.ir import stdlib_bindings
from pcc.ir.compat import ir
from pcc.ir.managed import I32, I64, NULL, POINTER, word

from .types import OWNED_STRING, STATIC_STR, is_borrowed_str


_BUILD = {"to_owned": (), "to_string": (), "repeat": ("usize",),
          "replace": ("str", "str"), "replacen": ("str", "str", "usize")}
_USE = {"len": (), "capacity": (), "is_empty": (), "clear": (), "reserve": ("usize",), "push_str": ("str",)}
MUTATING = ("clear", "reserve", "push_str")


def method(checker, expr, callee, receiver, args):
    from .semantics import unify
    name = callee.value
    owned = receiver.ty == OWNED_STRING
    signature = (_USE if owned else _BUILD).get(name)
    if signature is None:
        return None
    if callee.type_arguments is not None or len(args) != len(signature):
        raise callee.token.error("invalid arguments to " + name)
    if name in MUTATING and checker.place(receiver) is not None and not checker.mutable_place(receiver):
        raise receiver.token.error("cannot borrow immutable String as mutable (rustc E0596)")
    for arg, expected in zip(args, signature):
        ty = checker.expression(arg)
        if expected == "usize":
            unify(expected, ty, arg.token)
        elif ty != STATIC_STR and not is_borrowed_str(ty):
            raise arg.token.error(name + " requires a string slice")
    expr.children, expr.value = [receiver, *args], name
    if owned:
        expr.kind = "string_method"
        expr.ty = "()" if name in MUTATING else "bool" if name == "is_empty" else "usize"
    else:
        expr.kind, expr.ty = "string_alloc", OWNED_STRING
    return expr.ty


def validate_uses(expr):
    for child in expr.children:
        if child.ty == OWNED_STRING and expr.kind not in (
                "let", "discard", "wildcard_let", "group", "string_method", "std_output"):
            raise child.token.error("owned String requires a local binding or a non-retaining operation")


# The three words belong to this function. An empty slot can always be dropped.
DATA, LENGTH, CAPACITY = range(3)
LAYOUT = ir.LiteralStructType([POINTER, I64, I64])


def field(b, owner, index):
    return b.gep(owner, [ir.Constant(I32, 0), ir.Constant(I32, index)])


def allocate(lower, expr):
    b = lower.builder
    slot = b.alloca(LAYOUT, name="string.owner")
    b.store(NULL, field(b, slot, DATA))
    b.store(word(0), field(b, slot, LENGTH))
    b.store(word(0), field(b, slot, CAPACITY))
    lower.string_owners.append(slot)
    lower.temps[id(expr)] = slot


def _call(lower, name, owner, *args):
    # This is the ownership boundary. The general leaf catalog never
    # allocates, frees an owner, or adopts a pointer.
    b = lower.builder
    drop = name == "drop"
    symbol = "pcc_string_" + name
    parameters = [POINTER] + {"drop": [], "reserve": [I64], "append": [POINTER, I64]}[name]
    signature = ir.FunctionType(ir.VoidType() if drop else I64, parameters)
    fn = lower.module.globals.get(symbol)
    if fn is None:
        fn = ir.Function(lower.module, signature, symbol)
    elif fn.function_type != signature or fn.blocks:
        raise ValueError("incompatible String storage ABI: " + symbol)
    lower.module.requires_stdlib_runtime = True
    result = b.call(fn, [b.bitcast(owner, POINTER), *args])
    if not drop:
        require(lower, b.icmp_signed("==", result, word(0)))


def require(lower, ok):
    b = lower.builder
    failed, ready = (lower.function.append_basic_block("string." + part) for part in ("failed", "ready"))
    b.cbranch(ok, ready, failed)
    b.position_at_end(failed)
    abort = lower.module.globals.get("abort")
    if abort is None:
        abort = ir.Function(lower.module, ir.FunctionType(ir.VoidType(), []), "abort")
    b.call(abort, [])
    b.unreachable()
    b.position_at_end(ready)


def drop_locals(lower):
    for slot in reversed(lower.string_owners):
        _call(lower, "drop", slot)


def span(b, slot):
    return [b.load(field(b, slot, DATA)), b.load(field(b, slot, LENGTH))]


def emit(lower, expr):
    b, name = lower.builder, expr.value
    values = []
    for child in expr.children:
        value = lower.expression(child)
        if b.block.is_terminated:
            return None
        if child.ty == STATIC_STR or is_borrowed_str(child.ty):
            values.extend(stdlib_bindings.span_values(b, value))
        else:
            values.append(value)
    if expr.kind == "string_method":
        owner, *args = values
        length = field(b, owner, LENGTH)
        if name == "len":
            return b.load(length)
        if name == "capacity":
            return b.load(field(b, owner, CAPACITY))
        if name == "is_empty":
            return b.icmp_unsigned("==", b.load(length), word(0))
        if name == "clear":
            b.store(word(0), length)
        else:
            _call(lower, "append" if name == "push_str" else "reserve", owner, *args)
        return None

    owner = lower.temps[id(expr)]
    # Re-entry through a loop reuses this construction site. No reference
    # or assignment to an outer binding can carry the old value past it.
    _call(lower, "drop", owner)
    if name in ("to_owned", "to_string"):
        _call(lower, "append", owner, *values)
        return owner
    symbol = "pcc_buffer_repeat" if name == "repeat" else "pcc_utf8_replace"
    if name == "replace":
        values.append(word((1 << 63) - 1))
    size = stdlib_bindings.call(lower.module, b, symbol, [NULL, word((1 << 63) - 1), *values])
    _call(lower, "reserve", owner, size)
    target = b.load(field(b, owner, DATA))
    written = stdlib_bindings.call(lower.module, b, symbol, [target, size, *values])
    require(lower, b.icmp_signed("==", size, written))
    b.store(size, field(b, owner, LENGTH))
    return owner

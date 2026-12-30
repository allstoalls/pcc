"""A flag that says no more than its slot is not kept, and a function releases what it did."""
from __future__ import annotations

import random
import subprocess

import pytest

from pcc.ir import ir
from tests.python.random_ir_programs import LINUX_START
from tests.python.test_indexed_flags import FALSE, I1, I64, LINUX, TRUE, _edge, _finish, _flag, _function
from tests.python.test_indexed_slot_promotion import _counts, _source

PTR = I64.as_pointer()
NULL = ir.Constant(PTR, None)


def _runtime(module, bodies=False):
    """The calls that a function lets go of its slots with. With ``bodies``
    they write down each value that they release."""
    def declare(name, arguments):
        return ir.Function(module, ir.FunctionType(ir.VoidType(), arguments), name=name)

    clear = declare("pcc_gc_clear_root", [PTR.as_pointer()])
    store = declare("pcc_gc_store_root", [PTR.as_pointer(), PTR])
    owned = declare("pcc_gc_clear_owned_root", [PTR.as_pointer(), I64])
    if bodies:
        log = ir.GlobalVariable(module, I64, name="log")
        log.linkage = "internal"
        log.initializer = ir.Constant(I64, 7)
        empty = clear.append_basic_block("entry")
        some, end = clear.append_basic_block("some"), clear.append_basic_block("end")
        builder = ir.IRBuilder(empty)
        value = builder.load(clear.args[0])
        builder.store(NULL, clear.args[0])
        builder.cbranch(builder.icmp_unsigned("==", value, NULL), end, some)
        builder.position_at_end(some)
        mixed = builder.mul(builder.load(log), ir.Constant(I64, 6364136223846793005))
        builder.store(builder.add(mixed, builder.ptrtoint(value, I64)), log)
        builder.branch(end)
        builder.position_at_end(end)
        builder.ret_void()
        builder = ir.IRBuilder(store.append_basic_block("entry"))
        builder.call(clear, [store.args[0]])
        builder.store(store.args[1], store.args[0])
        builder.ret_void()
        builder = ir.IRBuilder(owned.append_basic_block("entry"))
        held, end = owned.append_basic_block("held"), owned.append_basic_block("end")
        builder.cbranch(builder.icmp_signed("!=", owned.args[1], ir.Constant(I64, 0)), held, end)
        builder.position_at_end(held)
        builder.call(clear, [owned.args[0]])
        builder.branch(end)
        builder.position_at_end(end)
        builder.ret_void()
    return clear, store, owned


class _Names:
    """The names of a function: each has a slot and a flag, as code for Python has."""

    def __init__(self, module, function, builder, count):
        self.module, self.function, self.builder = module, function, builder
        self.clear, self.store, self.owned = (module.globals[name] for name in (
            "pcc_gc_clear_root", "pcc_gc_store_root", "pcc_gc_clear_owned_root"))
        self.slots, self.flags = [], []
        for index in range(count):
            slot = builder.alloca(PTR, name=f"x{index}")
            builder.store(NULL, slot)
            self.slots.append(slot)
            self.flags.append(_flag(builder, f"x{index}.owned"))
        self.blocks = 0

    def block(self, name):
        self.blocks += 1
        return self.function.append_basic_block(f"{name}{self.blocks}")

    def drop(self, index, plain=True):
        """Let go of a name's value if its flag says that it owns one."""
        release, after = self.block("release"), self.block("after")
        self.builder.cbranch(self.builder.load(self.flags[index]), release, after)
        self.builder.position_at_end(release)
        self.builder.store(FALSE, self.flags[index])
        if plain:
            self.builder.call(self.store, [self.slots[index], NULL])
        else:
            self.builder.call(self.clear, [self.slots[index]])
        self.builder.branch(after)
        self.builder.position_at_end(after)

    def fill(self, index, value):
        self.builder.store(value, self.slots[index])
        self.builder.store(TRUE, self.flags[index])

    def take(self, index):
        """The value goes elsewhere."""
        value = self.builder.load(self.slots[index])
        self.builder.store(NULL, self.slots[index])
        self.builder.store(FALSE, self.flags[index])
        return value

    def landing(self):
        for slot, flag in zip(self.slots, self.flags):
            self.builder.call(self.owned, [slot, self.builder.zext(self.builder.load(flag), I64)])


def _one_name(monkeypatch, change=None):
    """``if c: x = value elif d: x = value`` and the end of the function, which has an error's way out, too."""
    module = _source(monkeypatch, ("mem2reg",), LINUX)
    _runtime(module)
    use = ir.Function(module, ir.FunctionType(I64, [I64]), name="use")
    function, builder = _function(module, "one", [I64, PTR])
    names = _Names(module, function, builder, 1)
    early, between, some, join, failed = (names.block(name) for name in ("early", "between", "some", "join", "failed"))
    builder.cbranch(builder.icmp_signed("<", function.args[0], ir.Constant(I64, 5)), early, between)
    builder.position_at_end(early)
    names.fill(0, function.args[1])
    builder.branch(join)
    builder.position_at_end(between)
    builder.cbranch(builder.icmp_signed("<", function.args[0], ir.Constant(I64, 9)), some, join)
    builder.position_at_end(some)
    builder.store(function.args[1], names.slots[0])
    if change == "a call in between":
        builder.call(use, [ir.Constant(I64, 1)])
    if change != "no write":
        builder.store(TRUE if change != "zero" else FALSE, names.flags[0])
    if change == "zero over a value":
        builder.store(FALSE, names.flags[0])
    if change == "unknown":
        builder.store(builder.icmp_signed("==", function.args[0], ir.Constant(I64, 4)), names.flags[0])
    builder.branch(join)
    builder.position_at_end(join)
    _edge(builder, builder.icmp_signed("==", builder.call(use, [ir.Constant(I64, 2)]), ir.Constant(I64, 0)), failed)
    if change == "counted":
        builder.call(use, [builder.zext(builder.load(names.flags[0]), I64)])
    if change == "turned":
        turned = builder.xor(builder.load(names.flags[0]), TRUE)
        builder.call(use, [builder.zext(turned, I64)])
    if change == "more in the way":
        release, after = names.block("release"), names.block("after")
        builder.cbranch(builder.load(names.flags[0]), release, after)
        builder.position_at_end(release)
        builder.store(FALSE, names.flags[0])
        builder.call(names.clear, [names.slots[0]])
        builder.call(use, [ir.Constant(I64, 3)])
        builder.branch(after)
        builder.position_at_end(after)
    else:
        names.drop(0)
    builder.ret(ir.Constant(I64, 0))
    builder.position_at_end(failed)
    names.landing()
    builder.ret(ir.Constant(I64, 1))
    return _finish(module)


def test_a_flag_that_says_what_its_slot_says_is_gone(monkeypatch):
    parsed = _one_name(monkeypatch)
    counts = _counts(parsed)
    # The slot and its three writes are left.
    assert counts["alloca"] == 1 and not counts.get("load") and counts["store"] == 3


@pytest.mark.parametrize("change", [
    "a call in between", "no write", "zero", "zero over a value", "unknown", "counted", "turned", "more in the way",
])
def test_any_other_flag_is_asked(monkeypatch, change):
    counts = _counts(_one_name(monkeypatch, change))
    assert counts["alloca"] == 2 and counts["load"] >= 1


def test_two_flags_of_one_slot_are_asked(monkeypatch):
    module = _source(monkeypatch, ("mem2reg",), LINUX)
    _runtime(module)
    function, builder = _function(module, "one", [I64, PTR])
    names = _Names(module, function, builder, 1)
    names.slots.append(names.slots[0])
    names.flags.append(_flag(builder, "y.owned"))
    some, join, failed = names.block("some"), names.block("join"), names.block("failed")
    builder.cbranch(builder.icmp_signed("<", function.args[0], ir.Constant(I64, 9)), some, join)
    builder.position_at_end(some)
    names.fill(0, function.args[1])
    builder.branch(join)
    builder.position_at_end(join)
    _edge(builder, builder.icmp_signed("==", function.args[0], ir.Constant(I64, 0)), failed)
    names.drop(0)
    builder.ret(ir.Constant(I64, 0))
    builder.position_at_end(failed)
    names.landing()
    builder.ret(ir.Constant(I64, 1))
    assert _counts(_finish(module))["alloca"] == 2


_BORROWED = (
    "writer", "zero offset", "spilled address", "selected address",
    "frame address", "unpack vector read",
)
_OBSERVED = ("external store", "phi", "stale branch", "stale call") + _BORROWED


def _borrow(module, b, slot, value, change, frame):
    """Write through another name for the slot, leaving the ownership bit alone."""
    zero = ir.Constant(I64, 0)
    if change in ("writer", "frame address"):
        passed = slot if frame is None else frame
        writer = ir.Function(
            module, ir.FunctionType(ir.VoidType(), [passed.type, PTR]), name="write_borrowed"
        )
        body = ir.IRBuilder(writer.append_basic_block("entry"))
        address = writer.args[0] if frame is None else body.gep(writer.args[0], [zero, zero])
        body.store(writer.args[1], address)
        body.ret_void()
        b.call(writer, [passed, value])
    elif change == "zero offset":
        b.store(value, b.gep(slot, [zero]))
    elif change == "spilled address":
        address = b.alloca(slot.type)
        b.store(slot, address)
        b.store(value, b.load(address))
    elif change == "unpack vector read":
        roots = b.alloca(ir.ArrayType(slot.type, 1))
        unpack = ir.Function(
            module, ir.FunctionType(I64, [PTR, roots.type, I64, I64]), name="py_unpack_into_roots"
        )
        ir.IRBuilder(unpack.append_basic_block("entry")).ret(zero)
        b.store(slot, b.gep(roots, [zero, zero]))
        b.call(unpack, [value, roots, ir.Constant(I64, 1), zero])
        b.store(value, b.load(b.gep(roots, [zero, zero])))
    else:
        other = b.alloca(PTR)
        b.store(value, b.select(b.icmp_unsigned("!=", value, NULL), slot, other))


def _release_probe(monkeypatch, target, passes, change, condition):
    """Taking the release edge is observable on this path, even when the slot is empty."""
    module = _source(monkeypatch, passes, target)
    _runtime(module, bodies=True)
    function, b = _function(module, "probe", [I64, PTR])
    names = _Names(module, function, b, 1)
    frame = None
    if change == "frame address":
        frame = b.alloca(ir.ArrayType(PTR, 2))
        zero = ir.Constant(I64, 0)
        names.slots[0] = b.gep(frame, [zero, zero])
        b.store(NULL, names.slots[0])
    slot, flag = names.slots[0], names.flags[0]
    early, join, release, after = (names.block(s) for s in ("early", "join", "release", "after"))
    old, new = ir.Constant(I64, 7), ir.Constant(I64, 33)
    b.cbranch(b.icmp_signed("!=", function.args[0], ir.Constant(I64, 0)), early, join)
    b.position_at_end(early)
    names.fill(0, function.args[1])
    b.branch(join)
    b.position_at_end(join)
    if change in _BORROWED:
        _borrow(module, b, slot, function.args[1], change, frame)
    owned = b.load(flag)
    if change in ("stale branch", "stale call"):
        names.fill(0, function.args[1])
    if change == "stale call":
        b.call(names.owned, [slot, b.zext(owned, I64)])
        owned = b.icmp_unsigned("==", b.load(slot), NULL)
    b.cbranch(owned, release, after)
    b.position_at_end(release)
    b.store(FALSE, flag)
    b.call(names.clear, [slot])
    if change == "external store":
        b.store(new, function.args[1])
    b.branch(after)
    b.position_at_end(after)
    if change == "phi":
        result = b.phi(I64)
        result.add_incoming(old, join)
        result.add_incoming(new, release)
    elif change in ("stale branch", "stale call") or change in _BORROWED:
        result = b.select(b.icmp_unsigned("==", b.load(slot), NULL), new, old)
    else:
        result = b.load(function.args[1])
    names.landing()
    b.ret(result)

    i32 = ir.IntType(32)
    main = ir.Function(module, ir.FunctionType(i32, []), name="main")
    b = ir.IRBuilder(main.append_basic_block("entry"))
    out = b.alloca(I64)
    b.store(old, out)
    b.ret(b.trunc(b.call(function, [ir.Constant(I64, condition), out]), i32))
    return _finish(module)


@pytest.mark.parametrize("change", _OBSERVED)
@pytest.mark.parametrize("target", (LINUX, "x86_64-pc-windows-msvc", "aarch64-unknown-linux-gnu",
                                    "arm64-apple-darwin"))
def test_observable_release_keeps_its_condition(monkeypatch, target, change):
    from pcc.backend.self_backend_kernel import get_indexed_function_kernel

    module = _release_probe(monkeypatch, target, ("mem2reg", "sroa"), change, 0)
    kernel = next(get_indexed_function_kernel(f) for f in module.functions if f.name == "probe")
    join = kernel.block_names.index("join2")
    assert kernel.block_phi_fact(join).second == 1
    assert kernel.terminator_successor_count(join) == 2


def test_unpacked_names_have_no_flags(monkeypatch):
    """The cell of a name owns its value: no flag says so, and none is left for the pass."""
    from pcc.frontends.python import type_infer
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.ir.optimization import indexed_flags

    source = """
def assign(pair, condition):
    if condition:
        x = 'held'
    x, y = pair
    return x, y

def iterate(pairs, condition):
    if condition:
        x = 'held'
    for x, y in pairs:
        print(x, y)
"""
    typed = type_infer.infer_module(parse_and_lift(source, "paired.py", "paired"))
    settle = indexed_flags.settle_flags
    flags = {}

    def seen(function, builder, *rest):
        seed = builder.seed
        flags[function.name] = {
            part for value, kind in enumerate(seed.alloca_type_ids)
            if kind >= 0 and seed.types[kind].kind == "int" and seed.types[kind].width == 1
            for part in seed.value_names[value].split(".")
        }
        return settle(function, builder, *rest)

    monkeypatch.setattr(indexed_flags, "settle_flags", seen)
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", "1")
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", "1")
    codegen = L1CodeGen(typed, ir_scaffold_mode="on")
    codegen._target_triple = "arm64-apple-darwin"
    codegen.module._direct_indexed_passes = ("mem2reg", "sroa")
    codegen._generate_initial_module()
    _finish(codegen.module)
    for function in ("user_paired_assign", "user_paired_iterate"):
        assert not {"x", "y"} & flags[function]


def test_a_returned_ownership_word_is_observable(monkeypatch):
    module = _source(monkeypatch, ("mem2reg",), LINUX)
    _runtime(module)
    function, b = _function(module, "status", [I64, PTR])
    names = _Names(module, function, b, 1)
    fill, join, failed = (names.block(s) for s in ("fill", "join", "failed"))
    b.cbranch(b.icmp_signed("!=", function.args[0], ir.Constant(I64, 0)), fill, join)
    b.position_at_end(fill)
    names.fill(0, function.args[1])
    b.branch(join)
    b.position_at_end(join)
    _edge(b, b.icmp_signed("==", function.args[0], ir.Constant(I64, 2)), failed)
    b.ret(b.zext(b.load(names.flags[0]), I64))
    b.position_at_end(failed)
    names.landing()
    b.ret(ir.Constant(I64, 2))
    assert _counts(_finish(module))["load"] >= 1


@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
@pytest.mark.parametrize("change", _OBSERVED)
def test_release_arm_keeps_its_effects(monkeypatch, tmp_path, change):
    from pcc.backend.macho_exec import link_executable
    from pcc.backend.native_object import decode_packed_native_object
    from pcc.backend.target_objects import emit_indexed_assembly, encode_assembly_object

    target = "arm64-apple-darwin"
    for passes in ((), ("mem2reg", "sroa")):
        for condition, expected in ((0, 7), (1, 33)):
            module = _release_probe(monkeypatch, target, passes, change, condition)
            obj = encode_assembly_object(emit_indexed_assembly(module, optimize=True), target)
            exe = tmp_path / f"release-{len(passes)}-{condition}"
            exe.write_bytes(link_executable([decode_packed_native_object(obj)]))
            exe.chmod(0o755)
            assert subprocess.run([str(exe)], timeout=10).returncode == expected, (passes, condition)


def _random_function(module, choose, number):
    """A function of names that ends, whatever the ways out of its blocks do."""
    function, builder = _function(module, f"random{number}", [I64])
    names = _Names(module, function, builder, choose.randint(1, 4))
    names.function = function
    body = [function.append_basic_block(f"body{index}") for index in range(choose.randint(2, 8))]
    failed, done = function.append_basic_block("failed"), function.append_basic_block("done")
    left = builder.alloca(I64, name="left")
    seen = builder.alloca(I64, name="seen")
    builder.store(ir.Constant(I64, 30), left)
    builder.store(function.args[0], seen)
    made = [100]

    def bit():
        mixed = builder.add(builder.mul(builder.load(seen), ir.Constant(I64, 6364136223846793005)), ir.Constant(I64, choose.randint(1, 99)))
        builder.store(mixed, seen)
        return builder.icmp_signed("==", builder.and_(builder.lshr(mixed, ir.Constant(I64, 33)), ir.Constant(I64, 3)),
                                   ir.Constant(I64, choose.randint(0, 3)))

    builder.branch(body[0])
    for block in body:
        builder.position_at_end(block)
        less = builder.sub(builder.load(left), ir.Constant(I64, 1))
        builder.store(less, left)
        _edge(builder, builder.icmp_signed("<", less, ir.Constant(I64, 1)), done)
        for _ in range(choose.randint(0, 6)):
            index = choose.randrange(len(names.slots))
            kind = choose.randrange(8)
            if kind < 4:
                made[0] += 1
                names.drop(index, choose.random() < 0.5)
                names.fill(index, builder.inttoptr(ir.Constant(I64, made[0]), PTR))
            elif kind < 6:
                names.drop(index, choose.random() < 0.5)
            elif kind == 6:
                builder.store(builder.add(builder.load(seen), builder.ptrtoint(names.take(index), I64)), seen)
            else:
                _edge(builder, bit(), failed)
        ways = choose.sample(body + [done], 2)
        if choose.random() < 0.3:
            builder.branch(ways[0])
        else:
            builder.cbranch(bit(), *ways)
    builder.position_at_end(failed)
    names.landing()
    builder.ret(ir.Constant(I64, 1))
    builder.position_at_end(done)
    order = list(range(len(names.slots)))
    choose.shuffle(order)
    for index in order:
        names.drop(index)
    builder.ret(builder.load(seen))
    return function


def _program(monkeypatch, passes, seed):
    module = _source(monkeypatch, passes, LINUX)
    _runtime(module, bodies=True)
    choose = random.Random(seed)
    functions = [_random_function(module, choose, number) for number in range(10)]
    _function_, builder = _function(module, "checksum", [])
    total = ir.Constant(I64, 0)
    for function in functions:
        for argument in (0, 1, 77, 123456789, 987654321987, -5):
            total = builder.add(builder.mul(total, ir.Constant(I64, 31)), builder.call(function, [ir.Constant(I64, argument)]))
            total = builder.add(builder.mul(total, ir.Constant(I64, 31)), builder.load(module.globals["log"]))
    builder.ret(total)
    return module


@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
@pytest.mark.parametrize("first", range(0, 24, 6))
def test_random_functions_release_the_same(monkeypatch, tmp_path, first):
    from pcc.backend.elf_x86_64 import link_static_executable, parse_relocatable
    from pcc.backend.target_objects import emit_indexed_assembly, encode_assembly_object
    from pcc.backend.x86_64_asm_driver import assemble_file
    from pcc.ir.optimization import indexed_flags

    implied = []
    find = indexed_flags._implied

    def found(*arguments):
        implied.append(find(*arguments))
        return implied[-1]

    monkeypatch.setattr(indexed_flags, "_implied", found)
    for seed in range(first, first + 6):
        printed = []
        for passes in ((), ("mem2reg", "sroa")):
            parsed = _finish(_program(monkeypatch, passes, seed))
            data = encode_assembly_object(emit_indexed_assembly(parsed, optimize=True), LINUX)
            path = tmp_path / f"names{seed}-{len(passes)}"
            path.write_bytes(link_static_executable([assemble_file(LINUX_START), parse_relocatable(data)]))
            path.chmod(0o755)
            ran = subprocess.run([str(path)], capture_output=True, timeout=60)
            assert ran.returncode == 0 and int.from_bytes(ran.stdout[8:], "little") == 65, seed
            printed.append(ran.stdout[:8])
        assert printed[0] == printed[1], seed
    assert sum(bits != 0 for bits in implied) > 30

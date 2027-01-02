"""Flags whose value is known where they are read are settled, and nothing else changes."""
from __future__ import annotations

import random
import subprocess

import pytest

from pcc.backend.self_backend_kernel import get_indexed_function_kernel
from pcc.backend.self_backend_verify import verify_parsed_module
from pcc.ir import ir
from tests.python.random_ir_programs import LINUX_START
from tests.python.test_indexed_slot_promotion import _counts, _source

LINUX = "x86_64-unknown-linux-gnu"
I1, I64 = ir.IntType(1), ir.IntType(64)
FALSE, TRUE = ir.Constant(I1, 0), ir.Constant(I1, 1)


def _finish(module):
    parsed = module.direct_indexed_module()
    assert module._direct_indexed_fallback_records == 0
    verify_parsed_module(parsed)
    return parsed


def _flag(builder, name, value=FALSE):
    flag = builder.alloca(I1, name=name)
    builder.store(value, flag)
    return flag


def _function(module, name, arguments):
    function = ir.Function(module, ir.FunctionType(I64, arguments), name=name)
    return function, ir.IRBuilder(function.append_basic_block("entry"))


def _edge(builder, condition, block):
    assert ir.IRBuilder_try_inline_error_edge(builder, condition, block, 1)


def _releases(module):
    release = ir.Function(module, ir.FunctionType(I64, [I64]), name="release")
    return lambda builder, number: builder.call(release, [ir.Constant(I64, number)])


def _calls(module, name):
    """What a function passes to its calls, by block."""
    kernel = next(get_indexed_function_kernel(f) for f in module.functions if f.name == name)
    found = {}
    for block_id, block_name in enumerate(kernel.block_names):
        fact = kernel.block_fact(block_id)
        for instruction in range(fact.first, fact.first + fact.second):
            metadata = kernel.instruction_metadata_by_id(instruction)
            if metadata.first == 5:
                header = kernel.call_header(metadata.second)
                found.setdefault(block_name, []).append(kernel.call_texts[kernel.call_arg(header.fourth).third])
    return found


def test_a_name_is_let_go_of_only_where_it_can_have_a_value(monkeypatch):
    """The code of ``x = new(); if c: x = new(); return``, where any call can fail."""
    module = _source(monkeypatch, ("mem2reg",), LINUX)
    release = _releases(module)
    function, builder = _function(module, "assigns", [I64])
    blocks = {name: function.append_basic_block(name) for name in (
        "old1", "first", "second", "old2", "assign2", "join", "old3", "done", "failed")}
    owned = _flag(builder, "x.owned")

    def assign(old, then, number):
        """Let go of what the name had, if it owned it, and go on with the new value."""
        failed = builder.icmp_signed("==", function.args[0], ir.Constant(I64, number))
        _edge(builder, failed, blocks["failed"])
        builder.cbranch(builder.load(owned), blocks[old], blocks[then])
        builder.position_at_end(blocks[old])
        builder.store(FALSE, owned)
        release(builder, number)
        builder.branch(blocks[then])
        builder.position_at_end(blocks[then])
        builder.store(TRUE, owned)

    assign("old1", "first", 1)
    builder.cbranch(builder.icmp_signed("<", function.args[0], ir.Constant(I64, 9)), blocks["second"], blocks["join"])
    builder.position_at_end(blocks["second"])
    assign("old2", "assign2", 2)
    builder.branch(blocks["join"])
    builder.position_at_end(blocks["join"])
    builder.cbranch(builder.load(owned), blocks["old3"], blocks["done"])
    builder.position_at_end(blocks["old3"])
    builder.store(FALSE, owned)
    release(builder, 3)
    builder.branch(blocks["done"])
    builder.position_at_end(blocks["done"])
    builder.ret(ir.Constant(I64, 0))
    builder.position_at_end(blocks["failed"])
    held = builder.zext(builder.load(owned), I64)
    builder.call(module.globals["release"], [held])
    builder.ret(ir.Constant(I64, 1))

    parsed = _finish(module)
    calls = _calls(parsed, "assigns")
    # Never before the first value, always before the second and at the end.
    assert "old1" not in calls and calls["old2"] == ["2"] and calls["old3"] == ["3"]
    counts = _counts(parsed)
    # Only the landing asks: the first failure comes before the name has a value.
    assert counts["load"] == 1 and counts["store"] == 2 and counts["alloca"] == 1


def test_a_flag_that_nobody_asks_leaves_the_frame(monkeypatch):
    module = _source(monkeypatch, ("mem2reg",), LINUX)
    function, builder = _function(module, "quiet", [I64])
    other = function.append_basic_block("other")
    flag = _flag(builder, "flag")
    _edge(builder, builder.icmp_signed("==", function.args[0], ir.Constant(I64, 3)), other)
    builder.store(TRUE, flag)
    builder.ret(builder.zext(builder.load(flag), I64))
    builder.position_at_end(other)
    builder.ret(builder.zext(builder.load(flag), I64))
    counts = _counts(_finish(module))
    assert not any(counts.get(kind) for kind in ("alloca", "load", "store"))


@pytest.mark.parametrize("use", ["call", "wide", "loop", "unwritten"])
def test_a_flag_that_something_else_can_write_is_asked(monkeypatch, use):
    module = _source(monkeypatch, ("mem2reg",), LINUX)
    function, builder = _function(module, "asked", [I64])
    failed = function.append_basic_block("failed")
    flag = builder.alloca(I1, name="flag")
    if use != "unwritten":
        builder.store(FALSE, flag)
    if use == "call":
        writer = ir.Function(module, ir.FunctionType(ir.VoidType(), [flag.type]), name="write")
        builder.call(writer, [flag])
    elif use == "wide":
        builder.store(ir.Constant(ir.IntType(8), 1), builder.bitcast(flag, ir.IntType(8).as_pointer()))
    elif use == "loop":
        again = function.append_basic_block("again")
        after = function.append_basic_block("after")
        builder.branch(again)
        builder.position_at_end(again)
        builder.load(flag)
        builder.store(TRUE, flag)
        builder.cbranch(builder.icmp_signed("<", function.args[0], ir.Constant(I64, 5)), again, after)
        builder.position_at_end(after)
    _edge(builder, builder.icmp_signed("==", function.args[0], ir.Constant(I64, 3)), failed)
    builder.ret(builder.zext(builder.load(flag), I64))
    builder.position_at_end(failed)
    builder.ret(builder.zext(builder.load(flag), I64))
    counts = _counts(_finish(module))
    if use == "loop":
        # It is known after the loop. In it either value can come, which is
        # the promotion's to settle, since no way out of a block asks.
        assert counts["phi"] == 1 and not counts.get("load")
    else:
        assert counts["load"] == 2


def _random_function(module, choose, number):
    """A function of flags that ends, whatever the ways out of its blocks do."""
    function, builder = _function(module, f"random{number}", [I64])
    body = [function.append_basic_block(f"body{index}") for index in range(choose.randint(2, 9))]
    landings = [function.append_basic_block(f"landing{index}") for index in range(choose.randint(1, 2))]
    done = function.append_basic_block("done")
    seen = builder.alloca(I64, name="seen")
    left = builder.alloca(I64, name="left")
    builder.store(function.args[0], seen)
    builder.store(ir.Constant(I64, 40), left)
    flags = [_flag(builder, f"flag{index}", choose.choice((FALSE, FALSE, TRUE))) for index in range(choose.randint(1, 5))]

    def bit():
        """A bit of what the function has seen, which nobody knows here."""
        shifted = builder.lshr(builder.load(seen), ir.Constant(I64, choose.randint(0, 9)))
        return builder.icmp_signed("==", builder.and_(shifted, ir.Constant(I64, 3)), ir.Constant(I64, choose.randint(0, 3)))

    def note(value):
        mixed = builder.mul(builder.load(seen), ir.Constant(I64, 6364136223846793005))
        builder.store(builder.add(mixed, value), seen)

    def steps(count):
        for _ in range(count):
            kind = choose.randrange(10)
            flag = choose.choice(flags)
            if kind < 4:
                builder.store(choose.choice((FALSE, TRUE)), flag)
            elif kind < 6:
                note(builder.zext(builder.load(flag), I64))
            elif kind == 6:
                builder.store(bit(), flag)
            elif kind == 7:
                builder.store(builder.load(choose.choice(flags)), flag)
            elif kind == 8:
                note(builder.select(builder.load(flag), ir.Constant(I64, 77), builder.load(seen)))
            else:
                _edge(builder, bit(), choose.choice(landings))

    builder.branch(body[0])
    for block in body + landings:
        builder.position_at_end(block)
        less = builder.sub(builder.load(left), ir.Constant(I64, 1))
        builder.store(less, left)
        _edge(builder, builder.icmp_signed("<", less, ir.Constant(I64, 1)), done)
        steps(choose.randint(0, 6))
        ways = choose.sample(body + [done], 2)
        kind = choose.randrange(4)
        if kind == 0:
            builder.branch(ways[0])
        else:
            builder.cbranch(builder.load(choose.choice(flags)) if kind < 3 else bit(), *ways)
    builder.position_at_end(done)
    for flag in flags:
        if choose.random() < 0.6:
            note(builder.zext(builder.load(flag), I64))
    builder.ret(builder.load(seen))
    return function


def _observed(monkeypatch):
    """What the pass finds in each function that has flags: its facts, answers, ways and what it leaves out."""
    from pcc.ir.optimization import indexed_flags

    seen = []
    close, unread = indexed_flags._close_ways, indexed_flags._unread_writes

    def closed(function, builder, ends, edges, facts, answers):
        seen.append([facts, dict(answers)])
        return close(function, builder, ends, edges, facts, answers)

    def left(facts, edges, answered):
        gone = unread(facts, edges, answered)
        seen[-1] += [list(edges), {block: set(positions) for block, positions in gone.items()}]
        return gone

    monkeypatch.setattr(indexed_flags, "_close_ways", closed)
    monkeypatch.setattr(indexed_flags, "_unread_writes", left)
    return seen


def _check_followed(facts, answers, edges):
    """``Followed`` of pcc/proof/settled_flags.py: no way leads to a block that expects less, and answers stand."""
    checked = 0
    for block, zero in facts.zero.items():
        can = {bit: {value for value, mask in ((0, zero), (1, facts.one[block])) if mask & bit} for bit in facts.bits.values()}
        heard = {}

        def within(target):
            for bit, values in can.items():
                allowed = {value for value, masks in ((0, facts.zero), (1, facts.one)) if masks[target] & bit}
                assert values <= allowed, (block, target, bit)

        for kind, _position, bit, detail in facts.events[block]:
            if kind == 0:
                heard[detail] = set(can[bit])
                if detail in answers:
                    assert heard[detail] == {answers[detail]} and not facts.escaped & bit
                    checked += 1
            elif kind == 1:
                known = facts.written(detail)
                can[bit] = {known} if known >= 0 else set(heard.get(detail, {0, 1}))
            else:
                within(detail)
        for target in edges[block]:
            within(target)
    return checked


def _is_read(facts, answers, edges, block, position, bit):
    """Whether some way on from there reads the flag before it is written."""
    waiting, visited = [(block, position)], set()
    while waiting:
        block, position = waiting.pop()
        for kind, at, flag, detail in facts.events[block]:
            if at <= position:
                continue
            if kind == 2 and detail not in visited:
                visited.add(detail)
                waiting.append((detail, -1))
            elif flag == bit and kind == 0 and detail not in answers:
                return True
            elif flag == bit and kind == 1:
                break
        else:
            for target in edges[block]:
                if target not in visited:
                    visited.add(target)
                    waiting.append((target, -1))
    return False


def test_the_facts_are_those_of_the_proof(monkeypatch):
    seen = _observed(monkeypatch)
    for seed in range(20):
        _finish(_program(monkeypatch, ("mem2reg", "sroa"), seed))
    answered = left = 0
    for facts, answers, edges, gone in seen:
        answered += _check_followed(facts, answers, edges)
        # A value that something holds by its name goes on being read.
        answers = {value: answer for value, answer in answers.items() if value not in facts.fixed}
        for block in facts.zero:
            for kind, position, bit, detail in facts.events[block]:
                out = position in gone.get(block, ())
                if kind == 0:
                    assert out == (detail in answers)
                elif kind == 1:
                    wanted = facts.escaped & bit or _is_read(facts, answers, edges, block, position, bit)
                    assert out == (not wanted), (block, position)
                    left += out
    assert len(seen) == 20 * 12 and answered > 200 and left > 200


def _program(monkeypatch, passes, seed):
    module = _source(monkeypatch, passes, LINUX)
    choose = random.Random(seed)
    functions = [_random_function(module, choose, number) for number in range(12)]
    _function_, builder = _function(module, "checksum", [])
    total = ir.Constant(I64, 0)
    for function in functions:
        for argument in (0, 1, 77, 123456789, 987654321987, -5):
            total = builder.add(builder.mul(total, ir.Constant(I64, 31)), builder.call(function, [ir.Constant(I64, argument)]))
    builder.ret(total)
    return module


@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
@pytest.mark.parametrize("first", range(0, 24, 6))
def test_random_functions_compute_the_same(monkeypatch, tmp_path, first):
    from pcc.backend.elf_x86_64 import link_static_executable, parse_relocatable
    from pcc.backend.target_objects import emit_indexed_assembly, encode_assembly_object
    from pcc.backend.x86_64_asm_driver import assemble_file

    for seed in range(first, first + 6):
        printed, asked = [], []
        for passes in ((), ("mem2reg", "sroa")):
            parsed = _finish(_program(monkeypatch, passes, seed))
            asked.append(_counts(parsed)["load"])
            data = encode_assembly_object(emit_indexed_assembly(parsed, optimize=True), LINUX)
            path = tmp_path / f"flags{seed}-{len(passes)}"
            path.write_bytes(link_static_executable([assemble_file(LINUX_START), parse_relocatable(data)]))
            path.chmod(0o755)
            ran = subprocess.run([str(path)], capture_output=True, timeout=60)
            assert ran.returncode == 0 and int.from_bytes(ran.stdout[8:], "little") == 65, seed
            printed.append(ran.stdout[:8])
        assert printed[0] == printed[1], seed
        assert asked[1] < asked[0], seed


def test_an_exit_that_many_ways_share_is_followed_once(monkeypatch):
    """Each of many tests goes to one exit with a flag of its own, as the cases of a dispatch do."""
    from pcc.ir.optimization import indexed_flags

    visits = []
    choice = indexed_flags._choice
    monkeypatch.setattr(indexed_flags, "_choice", lambda *a: visits.append(a[-1]) or choice(*a))
    module = _source(monkeypatch, ("mem2reg",), LINUX)
    release = _releases(module)
    function, builder = _function(module, "dispatch", [I64])
    cases = 60
    flags = [_flag(builder, f"x{number}.owned") for number in range(cases)]
    shared = function.append_basic_block("shared")
    for number, flag in enumerate(flags):
        found = function.append_basic_block(f"found{number}")
        after = function.append_basic_block(f"after{number}")
        builder.cbranch(builder.icmp_signed("==", function.args[0], ir.Constant(I64, number)), found, after)
        builder.position_at_end(found)
        builder.store(TRUE, flag)
        builder.branch(shared)
        builder.position_at_end(after)
    builder.branch(shared)
    builder.position_at_end(shared)
    for number, flag in enumerate(flags):
        owns = function.append_basic_block(f"owns{number}")
        after = function.append_basic_block(f"left{number}")
        builder.cbranch(builder.load(flag), owns, after)
        builder.position_at_end(owns)
        release(builder, number)
        builder.branch(after)
        builder.position_at_end(after)
    builder.ret(ir.Constant(I64, 0))
    _finish(module)
    blocks = 4 * cases + 2
    # _follow asks once a visit, and _close_ways once a block afterwards. A
    # pass whose facts let more flags be settled follows the blocks again.
    assert blocks <= len(visits) <= 4 * blocks, (blocks, len(visits))

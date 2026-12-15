"""A value needs a callee-saved register only where it is live across a call.

The function-wide allocator gives each value one linear interval from its
definition to its last use. Any call inside that interval forced x19-x28,
even a call in a block the value is not live in: in
``pcc_container_unlock`` the thread-state address and word are used after a
cold ``abort`` block laid out between their definition and their use, so
both took callee-saved registers and every call saved and restored x19/x20.
LLVM's live intervals have holes there. A call strictly inside the interval
now counts only if the value is live after it (used later in that block or
live out of it); calls at the interval's ends keep their rule. A fused
``madd`` reads its multiply operands at the consumer, after any call between
the two. An operand of an interior call that is not simple (nine integer
arguments, so the ninth goes on the stack) is read by that call's argument
setup, which writes x0-x8 first: it keeps x19-x28 although it is dead after
the call (``_format_float_short``'s tenth argument read the x7 the register
moves had written, so ``format(x, "e")`` printed ``E``). The programs
execute natively under both allocators.
"""
import re
import subprocess

import pytest

from pcc.backend.arm64_asm_driver import assemble_file
from pcc.backend.macho_exec import link_executable
from pcc.backend.self_backend_aarch64_darwin import emit_aarch64_darwin_asm
from pcc.backend.self_backend_aarch64_darwin_regalloc import (
    _PreciseCallCrossing, _call_crossing_needs_callee_saved,
)


def test_sparse_call_crossings_match_linear_liveness_rule():
    import random

    rng = random.Random(17)
    for _ in range(2500):
        blocks = sorted({0, *(rng.randrange(1, 32) for _ in range(5))})
        crossing = _PreciseCallCrossing(None, blocks)
        crossing.ready = True
        crossing.predecessors = [
            [b for b in range(len(blocks)) if rng.randrange(5) == 0] for _ in blocks
        ]
        crossing.def_block[0] = rng.randrange(len(blocks))
        start, end = sorted([rng.randrange(32), rng.randrange(32)])
        calls = sorted(rng.sample(range(32), rng.randrange(21)))
        simple = {call for call in calls if rng.randrange(2)} if rng.randrange(2) else None
        uses = [rng.randrange(32) for _ in range(rng.randrange(9))]
        for use in uses:
            crossing._note(0, crossing._block_of(use), use)
        live = crossing._live_out_blocks(0)
        expected = False
        for call in calls:
            if not start <= call <= end:
                continue
            hard = simple is None or call not in simple
            if call == end:
                expected |= hard
            else:
                block = crossing._block_of(call)
                expected |= (call == start or block in live or (hard and call in uses)
                             or any(pos > call and crossing._block_of(pos) == block for pos in uses))
        assert _call_crossing_needs_callee_saved(crossing, 0, start, end, calls, simple) == expected


@pytest.mark.parametrize("count", [24, 96, 384])
def test_dead_call_block_does_not_rescan_each_use_per_call(count):
    class CountUses(list):
        scans = 0
        reads = 0

        def __getitem__(self, index):
            self.reads += 1
            return super().__getitem__(index)

        def __iter__(self):
            self.scans += 1
            return super().__iter__()

        def __contains__(self, value):
            self.scans += 1
            return super().__contains__(value)

    # Block 0 reaches the use block directly. Calls in block 1 are dead
    # for this value, even though its layout interval covers every call.
    crossing = _PreciseCallCrossing(None, [0, 1, count + 1])
    crossing.ready = True
    crossing.predecessors = [[], [], [0]]
    positions = CountUses(range(count + 1, 2 * count + 1))
    crossing.use_positions[0] = positions
    crossing.use_blocks[0] = [2] * count
    assert not crossing.crosses(0, 0, count * 2, list(range(1, count + 1)), set())
    assert positions.scans <= 2
    assert positions.reads <= count


SOURCE = '''target triple = "arm64-apple-darwin"
@state = global i64 5
@calls = global i64 0
define void @cold() {
entry:
  %n = load i64, ptr @calls, align 8
  %n2 = add i64 %n, 100
  store i64 %n2, ptr @calls, align 8
  ret void
}
define void @note() {
entry:
  %n = load i64, ptr @calls, align 8
  %n2 = add i64 %n, 1
  store i64 %n2, ptr @calls, align 8
  ret void
}
define i64 @hole(ptr %p, i64 %k) {
entry:
  %v = load i64, ptr %p, align 8
  %bad = icmp eq i64 %v, 0
  br i1 %bad, label %fail, label %ok
fail:
  call void @cold()
  ret i64 -1
ok:
  %w = add i64 %v, %k
  store i64 %w, ptr %p, align 8
  ret i64 %w
}
define i64 @across(ptr %p, i64 %k) {
entry:
  %v = load i64, ptr %p, align 8
  call void @note()
  %w = add i64 %v, %k
  store i64 %w, ptr %p, align 8
  ret i64 %w
}
define i64 @loop_across(ptr %p, i64 %n) {
entry:
  %base = load i64, ptr %p, align 8
  br label %head
head:
  %i = phi i64 [ 0, %entry ], [ %i2, %body ]
  %s = phi i64 [ 0, %entry ], [ %s2, %body ]
  %c = icmp slt i64 %i, %n
  br i1 %c, label %body, label %done
body:
  call void @note()
  %s2 = add i64 %s, %base
  %i2 = add i64 %i, 1
  br label %head
done:
  ret i64 %s
}
define i64 @madd_across(i64 %a, i64 %b, i64 %c) {
entry:
  %m = mul i64 %a, %b
  call void @note()
  %r = add i64 %m, %c
  ret i64 %r
}
define i64 @sum9(i64 %a0, i64 %a1, i64 %a2, i64 %a3, i64 %a4, i64 %a5, i64 %a6, i64 %a7, i64 %a8) {
entry:
  %m1 = mul i64 %a1, 10
  %m2 = mul i64 %a2, 100
  %m3 = mul i64 %a3, 1000
  %m4 = mul i64 %a4, 10000
  %m5 = mul i64 %a5, 100000
  %m6 = mul i64 %a6, 1000000
  %m7 = mul i64 %a7, 10000000
  %m8 = mul i64 %a8, 100000000
  %s1 = add i64 %a0, %m1
  %s2 = add i64 %s1, %m2
  %s3 = add i64 %s2, %m3
  %s4 = add i64 %s3, %m4
  %s5 = add i64 %s4, %m5
  %s6 = add i64 %s5, %m6
  %s7 = add i64 %s6, %m7
  %s8 = add i64 %s7, %m8
  ret i64 %s8
}
define i64 @stack_operand(i64 %base, i64 %code, i64 %p, i64 %q, i64 %r, i64 %s, i64 %u) {
entry:
  %upper = icmp eq i64 %code, 69
  br i1 %upper, label %lift, label %keep
lift:
  %lifted = add i64 %code, 32
  br label %join
keep:
  br label %join
join:
  %code2 = phi i64 [ %lifted, %lift ], [ %code, %keep ]
  %flag = phi i64 [ 1, %lift ], [ 0, %keep ]
  %is_e = icmp eq i64 %code2, 101
  br i1 %is_e, label %exp, label %other
exp:
  %p1 = add i64 %p, 1
  br label %call
other:
  br label %other_end
call:
  %mode = phi i64 [ 2, %exp ], [ %mode_other, %other_end ]
  %prec = phi i64 [ %p1, %exp ], [ %p, %other_end ]
  %k = sub i64 %code2, 100
  %res = call i64 @sum9(i64 %base, i64 %k, i64 %mode, i64 %prec, i64 %q, i64 %r, i64 %s, i64 %u, i64 %flag)
  ret i64 %res
other_end:
  %mode_other = add i64 %p, 3
  br label %call
}
define i32 @main() {
entry:
  %h1 = call i64 @hole(ptr @state, i64 3)
  %z = alloca i64, align 8
  store i64 0, ptr %z, align 8
  %h2 = call i64 @hole(ptr %z, i64 3)
  %a1 = call i64 @across(ptr @state, i64 2)
  %l1 = call i64 @loop_across(ptr @state, i64 3)
  %md = call i64 @madd_across(i64 3, i64 4, i64 5)
  %so1 = call i64 @stack_operand(i64 1, i64 69, i64 2, i64 4, i64 5, i64 6, i64 8)
  %so2 = call i64 @stack_operand(i64 1, i64 101, i64 2, i64 4, i64 5, i64 6, i64 9)
  %calls = load i64, ptr @calls, align 8
  %c1 = icmp eq i64 %h1, 8
  %c2 = icmp eq i64 %h2, -1
  %c3 = icmp eq i64 %a1, 10
  %c4 = icmp eq i64 %l1, 30
  %c5 = icmp eq i64 %calls, 105
  %c6 = icmp eq i64 %md, 17
  %b1 = and i1 %c1, %c2
  %b2 = and i1 %b1, %c3
  %b3 = and i1 %b2, %c4
  %b4 = and i1 %b3, %c5
  %b5 = and i1 %b4, %c6
  %c7 = icmp eq i64 %so1, 186543211
  %c8 = icmp eq i64 %so2, 96543211
  %b6 = and i1 %b5, %c7
  %b7 = and i1 %b6, %c8
  %status = select i1 %b7, i32 0, i32 83
  ret i32 %status
}
'''


def _body(assembly: str, name: str) -> str:
    return re.search(r"^_" + name + r":\n(.*?)(?=\n\.p2align 2|\n\.section|\Z)",
                     assembly, re.S | re.M).group(1)


def test_callee_saved_registers_only_for_values_live_across_calls(monkeypatch):
    monkeypatch.setenv("PCC_SELF_CALLEE_SAVED_REGISTERS", "1")
    assembly = emit_aarch64_darwin_asm(SOURCE, optimize=True)
    # %v and %k are dead in the cold block: no callee-saved register.
    hole = _body(assembly, "hole")
    assert not re.search(r"\bx(19|2[0-8])\b", hole), hole
    # Live across the call: callee-saved, saved and restored.
    for name in ("across", "loop_across"):
        body = _body(assembly, name)
        assert re.search(r"\bstp x19, ", body), (name, body)
    # Every operand of the nine-argument call, the stacked %flag included,
    # is read from x19-x28, after nothing has overwritten it.
    stacked = _body(assembly, "stack_operand")
    store = re.search(r"mov x12, (x\d+)\n\s*str x12, \[sp\]", stacked)
    assert store and re.fullmatch(r"x(19|2[0-8])", store.group(1)), stacked


@pytest.mark.parametrize("registers", ("0", "1"))
def test_typed_and_text_emission_agree(monkeypatch, registers):
    from pcc.backend.self_backend_aarch64_darwin import emit_aarch64_darwin_indexed_transport
    from pcc.backend.self_backend_parse import parse_self_backend_module
    monkeypatch.setenv("PCC_SELF_CALLEE_SAVED_REGISTERS", registers)
    expected = assemble_file(emit_aarch64_darwin_asm(SOURCE, optimize=True))
    transport = emit_aarch64_darwin_indexed_transport(parse_self_backend_module(SOURCE),
                                                    optimize=True, structured_instructions=True)
    assert transport.assemble_sections() == expected


# owned Darwin arm64 execution
@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
@pytest.mark.parametrize("registers", ("0", "1"))
def test_call_crossing_programs_run(tmp_path, monkeypatch, registers):
    from pcc.backend.native_object import NativeObject
    from pcc.backend.self_backend_aarch64_darwin import emit_aarch64_darwin_indexed_transport
    from pcc.backend.self_backend_parse import parse_self_backend_module
    monkeypatch.setenv("PCC_SELF_CALLEE_SAVED_REGISTERS", registers)
    transport = emit_aarch64_darwin_indexed_transport(parse_self_backend_module(SOURCE),
                                                    optimize=True, structured_instructions=True)
    sections, undefined = transport.assemble_sections()
    data = NativeObject.from_sections(sections, undefined=undefined).to_macho()
    output = tmp_path / "crossing"
    output.write_bytes(link_executable([data], entry="_main"))
    output.chmod(0o755)
    ran = subprocess.run([str(output)], capture_output=True, text=True, timeout=10)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, "", "")

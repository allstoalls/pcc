"""The way that a program is likely to go lies in one piece on x86-64."""

import pytest

from pcc.backend import self_backend_x86_64_linux as x64
from pcc.backend.self_backend_x86_mir_layout import ordered_blocks

HEAD = 'target triple = "x86_64-unknown-linux-gnu"\n'


@pytest.fixture(autouse=True)
def typed_route(monkeypatch):
    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR", "1")
    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR_COMPACT", "1")


def _code(text: str) -> list[str]:
    assembly = x64.emit_x86_64_linux_asm(HEAD + text)
    lines = assembly.split("work:\n", 1)[1].split(".size work", 1)[0].splitlines()
    return [line.strip() for line in lines if line.strip()]


def _called_first(condition: str) -> str:
    """The function that the code after the branch calls when the branch is not taken."""
    code = _code(f"""declare i64 @yes(i64)
declare i64 @no(i64)
declare i64 @both(i64)
define i64 @work(i64 %x, i64 %y, ptr %p, ptr %q) {{
entry:
{condition}
  br i1 %c, label %holds, label %fails
holds:
  %a = call i64 @yes(i64 %x)
  %a2 = call i64 @both(i64 %a)
  %a3 = add i64 %a2, 1
  ret i64 %a3
fails:
  %b = call i64 @no(i64 %x)
  %b2 = call i64 @both(i64 %b)
  %b3 = add i64 %b2, 2
  ret i64 %b3
}}
""")
    return next(line for line in code if line.startswith("call"))


@pytest.mark.parametrize(("condition", "first"), [
    ("  %c = icmp eq ptr %p, null", "no"),
    ("  %c = icmp ne ptr %p, null", "yes"),
    ("  %c = icmp eq i64 %x, 0", "no"),
    ("  %c = icmp slt i64 %x, 0", "no"),
    ("  %c = icmp sge i64 %x, 0", "yes"),
    ("  %f = and i64 %x, 16\n  %c = icmp eq i64 %f, 0", "yes"),
    ("  %f = and i64 %x, 16\n  %c = icmp ne i64 %f, 0", "no"),
    ("  %c = icmp eq ptr %p, %q", "no"),
    ("  %c = icmp slt i64 %x, %y", "yes"),
    ("  %c = icmp sge i64 %x, %y", "no"),
    ("  %c = icmp ult i64 %x, 29", "yes"),
    # Nothing says which kind of object is likely: the source's order stays.
    ("  %c = icmp eq i64 %x, 4", "yes"),
    ("  %c = icmp ne i64 %x, 4", "yes"),
])
def test_the_likely_answer_goes_on_without_a_jump(condition, first):
    assert _called_first(condition) == "call " + first


@pytest.mark.parametrize("way_out", [
    "  ret i64 -1",
    "  br label %out",
    "  %s = call i64 @work.slow.0(i64 %x)\n  ret i64 %s",
])
def test_a_guard_lies_outside_of_the_way(way_out):
    code = _code(f"""declare i64 @step(i64)
declare i64 @work.slow.0(i64)
define i64 @work(i64 %x) {{
entry:
  %c = icmp eq i64 %x, 7
  br i1 %c, label %guard, label %on
guard:
{way_out}
on:
  %a = call i64 @step(i64 %x)
  %d = icmp eq i64 %a, 9
  br i1 %d, label %guard2, label %on2
guard2:
{way_out.replace("%s", "%t")}
on2:
  %b = call i64 @step(i64 %a)
  %e = call i64 @step(i64 %b)
  ret i64 %e
out:
  ret i64 0
}}
""")
    steps = [index for index, line in enumerate(code) if line in ("call step", "jmp step")]
    way = code[:steps[-1]]
    assert len(steps) == 3
    # Two tests that are not taken, and no other jump up to the last step.
    assert sum(line.startswith("j") for line in way) == 2 and not any(line.startswith("jmp") for line in way)


def test_what_an_unlikely_edge_moves_waits_at_the_end():
    code = _code("""declare i64 @step(i64)
define i64 @work(i64 %x) {
entry:
  %c = icmp slt i64 %x, 0
  br i1 %c, label %join, label %on
on:
  %a = call i64 @step(i64 %x)
  %a2 = call i64 @step(i64 %a)
  br label %join
join:
  %r = phi i64 [ 77, %entry ], [ %a2, %on ]
  %s = call i64 @step(i64 %r)
  %t = add i64 %s, 1
  ret i64 %t
}
""")
    end = max(index for index, line in enumerate(code) if line == "ret")
    assert next(index for index, line in enumerate(code) if line.startswith("mov") and line.endswith(", 77")) > end
    assert not any(line.startswith("jmp") for line in code[:end])


class _Kernel:
    """Blocks without a condition that says anything."""

    def __init__(self, count):
        self.block_names = [f"b{index}" for index in range(count)]


def test_each_block_has_one_place():
    import random
    from pcc.backend.self_backend_ir import (
        PARSED_INSTRUCTION_KIND_BR as BR, PARSED_INSTRUCTION_KIND_BR_COND as BR_COND, PARSED_INSTRUCTION_KIND_RET_VOID as RET_VOID,
    )
    from pcc.backend.self_backend_x86_mir import X86MIRBlock

    chance = random.Random(29)
    for _ in range(300):
        count = chance.randrange(1, 12)
        blocks = []
        for index in range(count):
            successors = tuple(chance.randrange(count) for _ in range(chance.randrange(3)))
            kind = (RET_VOID, BR, BR_COND)[len(successors)]
            blocks.append(X86MIRBlock(index, (), (), kind, (0,) if kind == BR_COND else (), successors))
        order = [block.block_id for block in ordered_blocks(_Kernel(count), blocks)]
        assert order[0] == 0 and sorted(order) == list(range(count))

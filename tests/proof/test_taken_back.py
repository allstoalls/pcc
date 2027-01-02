"""The count that the functional layer does not make: the compiler against the proof."""
from pathlib import Path

import pytest

from pcc.ir import objects
from pcc.ir.compat import ir
from pcc.ir.functional import primitives
from pcc.ir.functional.runtime import FunctionalRuntime
from pcc.ir.managed import I64, word
from pcc.proof import extract_taken_back as extract
from pcc.proof.session import CheckError, Session
from pcc.proof.source_shape import Unsupported
from tests.proof.support import confirm_natively

PROOF = Path(extract.__file__).parent

#: The theorems as they are to be read, so a weaker one fails here.
CLAIM = '''
from pcc.proof.collector_counted_code import release, retain
from pcc.proof.collector_counted_memory import Address, Host
from pcc.proof.heap_safety import Acquire, Heap, Release, perform
from pcc.proof.memory import At, Count, Done, Memory, World, bind
from pcc.proof.prelude import And, Both, Eq, Exists, Pair, Tt
from pcc.proof.runtime import Nat, Pi, nonneg
from pcc.proof.taken_back import counted_down, no_trace, same_counts, stays_alive, through
from pcc.proof.taken_back_source import Between, RetainsToo


def the_counts_are_the_same(h: Heap, v: Nat, others: list[Between], x: Nat) -> And[
        Eq[perform(through(perform(h, Acquire(v)), others), Release(v)).counts(x), through(h, others).counts(x)],
        Eq[perform(through(perform(h, Acquire(v)), others), Release(v)).owners(x), through(h, others).owners(x)]]:
    return same_counts(h, v, others, x)


def the_release_ends_nothing(h: Heap, v: Nat, others: list[Between], alive: Eq[1 <= h.counts(v), True]) -> Eq[
        through(perform(h, Acquire(v)), others).counts(v) == 1, False]:
    return stays_alive(h, v, others, alive)


def the_code_leaves_memory_alone(fuel: Nat, w: World, h: Host, m: Memory, empty: Nat, pools: Nat, v: Nat, n: Nat,
                                 there: Eq[m.heap(v)(0), Count(nonneg(n))], alive: Eq[1 <= n, True]) -> Exists[Memory, lambda after: And[
        Eq[bind(retain(w, h, m, empty, pools, Address(At(v, 0))), lambda k: lambda _: release(fuel, w, h, k, empty, pools, Address(At(v, 0)))),
           Done(after, Tt())],
        Pi[Nat, lambda b: Pi[Nat, lambda o: Eq[after.heap(b)(o), m.heap(b)(o)]]]]]:
    return Pair(counted_down(m, v, n), no_trace(fuel, w, h, m, empty, pools, v, n, there, alive))
'''


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "taken_back_source.py").read_text("utf-8") == extract.translate()


def test_the_theorems_check_and_say_what_they_should():
    proof = str(PROOF / "taken_back.py")
    session = Session()
    session.check_file(proof)
    confirm_natively(proof)
    session._check_source("<claim>", "claim", CLAIM)


def test_a_release_in_between_has_no_proof():
    source = extract.translate()
    old = "return perform(h, Acquire(v))"
    assert source.count(old) == 1
    session = Session()
    session._check_source("<changed>", "pcc.proof.taken_back_source",
                          source.replace(old, "return perform(h, Release(v))").replace("import Acquire,", "import Acquire, Release,"))
    with pytest.raises(CheckError) as error:
        session.load("pcc.proof.taken_back")
    assert Path(error.value.path).name == "taken_back.py"


@pytest.mark.parametrize("old,new", [
    ('"getelementptr", "load"))', '"getelementptr", "load", "store"))'),
    ('harmless = retain, f"@{self.prefix}has_tag("', 'harmless = retain, f"@{self.prefix}end("'),
    ("            elif name not in READS:\n                return False\n", ""),
    ("                if not any(item in text for item in harmless):\n                    return False\n", ""),
    ('if f"{retain}{value})" in text:', "if retain in text:"),
    ("not self.take_back(builder.block, value):", "not self.take_back(builder.block, value) and value:"),
])
def test_another_rule_is_refused(tmp_path, old, new):
    text = extract.SOURCE.read_text("utf-8")
    assert text.count(old) == 1
    changed = tmp_path / "objects.py"
    changed.write_text(text.replace(old, new), "utf-8")
    with pytest.raises(Unsupported):
        extract.translate(changed)


def test_a_helper_that_writes_is_refused():
    with pytest.raises(Unsupported, match="has_tag"):
        extract.translate(emitted=lambda: {"has_tag": ["load", "store", "ret"]})


def written(steps):
    """The calls that are left of a retain, ``steps`` and a release."""
    module = ir.Module("taken_back")
    runtime = FunctionalRuntime(module, "counted.", None, None)
    program = ir.Function(module, ir.FunctionType(ir.VoidType(), [I64, I64]), "program")
    builder = ir.IRBuilder(program.append_basic_block("entry"))
    value, other = program.args
    runtime.retain(builder, value)
    steps(runtime, builder, value, other)
    runtime.release(builder, value)
    builder.ret_void()
    return [item.text.split("@counted.")[1].split("(")[0] for item in program.blocks[0].instructions if item.opname == "call"]


def test_what_the_compiler_leaves_out():
    assert written(lambda *_: None) == []
    assert written(lambda runtime, b, value, other: primitives.has_tag(runtime, b, value, word(1))) == ["has_tag"]
    assert written(lambda runtime, b, value, other: runtime.retain(b, other)) == ["retain"]
    assert written(lambda runtime, b, value, other: runtime.read(b, value, objects.FIRST)) == []
    # What may end the object, and what writes, keep both.
    assert written(lambda runtime, b, value, other: runtime.release(b, other)) == ["retain", "release", "release"]
    assert written(lambda runtime, b, value, other: runtime.write(b, value, objects.FIRST, other)) == ["retain", "release"]

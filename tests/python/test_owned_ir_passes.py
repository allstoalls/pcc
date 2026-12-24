
from tests.owned_ir_validation import verify_ir_text
"""Owned optimizer kernels must run without importing an LLVM binding."""

from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[2]


def test_owned_scalar_and_cfg_passes_without_llvm():
    source = '''import importlib.abc
import sys
class RejectLLVM(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "llvmlite" or fullname.startswith("llvmlite.") or fullname == "pcc.ir.binding":
            raise AssertionError("external LLVM import: " + fullname)
sys.meta_path.insert(0, RejectLLVM())
from pcc.ir.optimization.instsimplify import simplify_module_text
from pcc.ir.optimization.simplifycfg import simplify_cfg_text
from pcc.ir.optimization.instcombine import instcombine_text
ir = """define i64 @execute(i64 %x) {
entry:
  %same = add i64 %x, 0
  %condition = icmp eq i64 1, 1
  br i1 %condition, label %yes, label %no
yes:
  %twice = add i64 %same, %same
  ret i64 %twice
no:
  ret i64 9
}
"""
ir, _ = simplify_module_text(ir)
ir, _ = simplify_cfg_text(ir)
ir, _ = instcombine_text(ir)
assert "add i64 %x, 0" not in ir, ir
assert "ret i64 9" not in ir, ir
assert "shl i64 %x, 1" in ir, ir
print("owned-optimizer-ok")
'''
    result = subprocess.run([sys.executable, "-c", source], cwd=ROOT,
                            capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == "owned-optimizer-ok"


@pytest.mark.parametrize("instruction", [
    "%unused = tail call i64 @effect()",
    "%unused = notail call i64 @effect()",
    "%unused = load volatile i64, ptr %p",
    "%unused = load atomic i64, ptr %p acquire, align 8",
    # Skips one variadic argument (PyArg_Parse's unused destinations).
    "%unused = va_arg ptr %p, ptr",
])
def test_owned_dce_preserves_effects_without_result_users(instruction):
    from pcc.ir.optimization.dce import dce_module_text

    source = "declare i64 @effect()\ndefine i64 @f(ptr %p) {\nentry:\n  " + instruction + "\n  ret i64 0\n}\n"
    result, _ = dce_module_text(source)
    assert instruction in result


def test_function_cleanup_keeps_module_call_effect_contracts():
    from pcc.ir.optimization.simplifycfg import simplify_cfg_text

    source = '''declare i64 @pure() memory(none) willreturn nounwind
declare i64 @effect()
define i64 @first() {
entry:
  %dead = call i64 @pure()
  %used_for_effect = call i64 @effect()
  br i1 true, label %yes, label %no
yes:
  ret i64 7
no:
  ret i64 9
}
define i64 @second() {
entry:
  %dead = call i64 @effect()
  ret i64 %dead
}
'''
    result, changed = simplify_cfg_text(source)
    assert changed
    assert "call i64 @pure()" not in result
    assert result.count("call i64 @effect()") == 2
    assert "ret i64 %dead" in result


def test_owned_inliner_without_llvm():
    source = '''import importlib.abc
import sys
class RejectLLVM(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "llvmlite" or fullname.startswith("llvmlite.") or fullname == "pcc.ir.binding":
            raise AssertionError("external LLVM import: " + fullname)
sys.meta_path.insert(0, RejectLLVM())
from pcc.ir.optimization.inline import inline_module
ir = """define internal i64 @twice(i64 %x) {
entry:
  %result = mul i64 %x, 2
  ret i64 %result
}
define i64 @execute() {
entry:
  %result = call i64 @twice(i64 21)
  ret i64 %result
}
"""
out, changed = inline_module(ir)
assert changed
assert "call i64 @twice" not in out, out
assert "ret i64 42" in out, out
print("owned-inline-ok")
'''
    result = subprocess.run([sys.executable, "-c", source], cwd=ROOT,
                            capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stdout + result.stderr


def test_instcombine_gives_each_rewritten_negation_its_own_name():
    # Two negations of one value are both rewritten in one round; each new
    # result must get a distinct SSA name (the freestanding runtime's
    # ``0 - offset`` pair once produced two ``%x.neg`` definitions).
    import re
    from collections import Counter

    from pcc.ir.optimization.instcombine import instcombine_text

    ir = """define i64 @f(i64 %a, i64 %b, i64 %x.neg) {
entry:
  %x = sub i64 %a, %b
  %n1 = sub i64 0, %x
  %n2 = sub i64 0, %x
  %c = icmp sgt i64 %n2, %x.neg
  %m = and i64 %n1, 7
  %z = zext i1 %c to i64
  %r = add i64 %m, %z
  ret i64 %r
}
"""
    out, changed = instcombine_text(ir)
    assert changed
    definitions = Counter(re.findall(r"^\s*%([\w.$-]+)\s*=", out, re.M))
    assert all(count == 1 for count in definitions.values()), out
    assert "x.neg" not in definitions, out
    verify_ir_text(out)


def test_local_name_replacement_preserves_prefixes_and_literals():
    from pcc.ir.optimization.text_tokens import replace_local_names

    source = '%answer = add i64 %a, %a.field ; keep %a\ncall void @f(ptr c"%a")\n'
    expected = '%answer = add i64 %renamed, %a.field ; keep %a\ncall void @f(ptr c"%a")\n'
    assert replace_local_names(source, {"a": "%renamed"}) == expected


def test_defined_inlining_preserves_external_symbols_and_replacement_boundaries():
    from pcc.ir.optimization.inline import inline_module

    source = '''define i64 @small(i64 %x) {
entry:
  %result = add i64 %x, 1
  ret i64 %result
}
define weak i64 @replaceable(i64 %x) {
entry:
  ret i64 %x
}
define i64 @kept(i64 %x) noinline {
entry:
  ret i64 %x
}
define i64 @caller(i64 %x) {
entry:
  %a = call i64 @small(i64 %x)
  %b = call i64 @replaceable(i64 %a)
  %c = call i64 @kept(i64 %b)
  ret i64 %c
}
'''
    out, changed = inline_module(source, include_definitions=True)
    assert changed
    assert "call i64 @small" not in out
    assert "define i64 @small" in out
    assert "call i64 @replaceable" in out
    assert "call i64 @kept" in out
    interposable = source + '!llvm.module.flags = !{!0}\n!0 = !{i32 1, !"SemanticInterposition", i32 1}\n'
    out, _ = inline_module(interposable, include_definitions=True)
    assert "call i64 @small" in out


def test_pointer_inline_rewrites_earlier_backedge_phi_uses():
    from pcc.ir.optimization.inline import inline_module

    source = '''define internal ptr @identity(ptr %value) {
entry:
  ret ptr %value
}
define ptr @loop(ptr %initial, i64 %limit) {
entry:
  br label %header
header:
  %current = phi ptr [ %initial, %entry ], [ %next, %body ]
  %index = phi i64 [ 0, %entry ], [ %increment, %body ]
  %keep = icmp slt i64 %index, %limit
  br i1 %keep, label %body, label %exit
body:
  %next = call ptr @identity(ptr %current)
  %increment = add i64 %index, 1
  br label %header
exit:
  ret ptr %current
}
'''
    result, changed = inline_module(source)
    assert changed
    assert "call ptr @identity" not in result
    assert "%next" not in result
    assert "[ %current, %body ]" in result


def test_owned_pass_dispatch_preserves_order_and_needs_no_host(monkeypatch):
    from pcc.frontends.python import pipeline

    def reject(*args, **kwargs):
        raise AssertionError("owned optimizer called a host subprocess")

    monkeypatch.setattr(pipeline.subprocess, "run", reject)
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "mem2reg,sroa,instsimplify,dce")
    ir = 'define i64 @value() {\nentry:\n  %p = alloca i64\n  store i64 42, ptr %p\n  %v = load i64, ptr %p\n  %dead = add i64 %v, 1\n  ret i64 %v\n}\n'
    results = pipeline._apply_python_ir_pass_pipeline_many(
        [("first", ir), ("second", ir)], default_raw="default",
    )
    assert [name for name, _ in results] == ["first", "second"]
    for _, text in results:
        assert "ret i64 42" in text
        assert "alloca" not in text
        assert "%dead" not in text


@pytest.mark.integration
def test_compiled_simplifier_preserves_each_function(
    tmp_path, pcc_runtime_archive, compiler_program_compiler,
):
    from pcc.ir.optimization.instsimplify import simplify_module_text
    from pcc.ir.optimization.inline import inline_module

    ir = "\n".join(
        "define i64 @function_" + str(index) + "(i64 %x) {\nentry:\n"
        "  %copy = add i64 %x, 0\n  ret i64 %copy\n}\n"
        for index in range(32)
    )
    ir += '''
define i64 @negative() {
entry:
  %value = sub i64 0, 1
  ret i64 %value
}
define i128 @wide() {
entry:
  %value = add i128 18446744073709551615, 1
  ret i128 %value
}
define i64 @signed_overflow() {
entry:
  %value = add nsw i64 9223372036854775807, 1
  ret i64 %value
}
define internal i64 @twice(i64 %x) {
entry:
  %value = mul i64 %x, 2
  ret i64 %value
}
define i64 @inlined() {
entry:
  %value = call i64 @twice(i64 21)
  ret i64 %value
}
define internal i64 @choose(i1 %condition) {
entry:
  br i1 %condition, label %yes, label %no
yes:
  ret i64 7
no:
  ret i64 9
}
define i64 @inlined_cfg(i1 %condition) {
entry:
  %value = call i64 @choose(i1 %condition)
  ret i64 %value
}
'''
    ir += '''
define i1 @boolean_roundtrip(i1 %condition) {
entry:
  %wide = zext i1 %condition to i64
  %check = icmp ne i64 %wide, 0
  ret i1 %check
}
define i1 @inverted_comparison(i64 %left, i64 %right) {
entry:
  %comparison = icmp slt i64 %left, %right
  %inverse = xor i1 %comparison, true
  ret i1 %inverse
}
define internal void @finish_dotted(i1 %condition) {
entry:
  br label %while.cond.9961
while.cond.9961:
  br i1 %condition, label %while.body.9962, label %while.end.9963
while.body.9962:
  br label %while.end.9963
while.end.9963:
  ret void
}
define void @call_dotted(i1 %condition) {
entry:
  call void @finish_dotted(i1 %condition)
  ret void
}
define ptr @pointer_roundtrip(ptr %pointer) {
entry:
'''
    previous = "%pointer"
    for index in range(128):
        current = "%copy" + str(index)
        ir += "  " + current + " = bitcast ptr " + previous + " to ptr\n"
        previous = current
    ir += "  ret ptr " + previous + "\n}\n"
    expected, _ = inline_module(ir)
    expected, _ = simplify_module_text(expected)
    input_path = tmp_path / "input.ll"
    output_path = tmp_path / "output.ll"
    input_path.write_text(ir)
    driver = tmp_path / "simplify_driver.py"
    driver.write_text('''import sys
from pcc.frontends.python.compiled_owned_passes import run_owned_passes

def main() -> None:
    with open(sys.argv[2], "r") as stream:
        text = stream.read()
    text = run_owned_passes(text, sys.argv[1].split(","))
    with open(sys.argv[3], "w") as stream:
        stream.write(text)

main()
''', encoding="utf-8")
    binary = tmp_path / "simplify_driver"
    compiler_program_compiler(str(driver), str(binary), backend="self",
                              ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary), "inline,instsimplify", str(input_path), str(output_path)],
                         capture_output=True, text=True, timeout=15)
    assert run.returncode == 0, run.stderr
    assert output_path.read_text() == expected

    # Use the same native driver for the memory tier, including a loop whose
    # carried value requires a PHI. Host dispatch alone cannot qualify this.
    from pcc.frontends.python.compiled_owned_passes import run_owned_passes

    memory_ir = '''define i64 @count(i64 %limit) {
entry:
  %slot = alloca i64
  store i64 0, ptr %slot
  br label %head
head:
  %value = load i64, ptr %slot
  %more = icmp slt i64 %value, %limit
  br i1 %more, label %body, label %done
body:
  %next = add i64 %value, 1
  store i64 %next, ptr %slot
  br label %head
done:
  ret i64 %value
}
'''
    input_path.write_text(memory_ir)
    run = subprocess.run([str(binary), "mem2reg,sroa", str(input_path), str(output_path)],
                         capture_output=True, text=True, timeout=15)
    assert run.returncode == 0, run.stderr
    promoted = output_path.read_text()
    assert promoted == run_owned_passes(memory_ir, ["mem2reg", "sroa"])
    assert "alloca" not in promoted
    assert " = phi i64 " in promoted


@pytest.mark.parametrize("chain", [False, True])
def test_cfg_return_fold_preserves_third_predecessor(chain):
    from pcc.ir.optimization.simplifycfg import simplify_cfg_text
    source = '''define RESULT @choose(i1 %outer, i1 %inner, ptr %a, ptr %b) {
entry:
  br i1 %outer, label %diamond, label %bypass
diamond:
  br i1 %inner, label %left, label %right
left:
  br label %merge
right:
  br label %merge
bypass:
  br label %merge
merge:
  %result = phi ptr [null, %bypass], [%a, %left], [%b, %right]
  RETURN_BODY
}
'''.replace('RESULT', 'i64' if chain else 'ptr').replace('RETURN_BODY',
    '%converted = ptrtoint ptr %result to i64\n  ret i64 %converted' if chain else 'ret ptr %result')
    verify_ir_text(source)
    result, _ = simplify_cfg_text(source)
    verify_ir_text(result)


def test_label_rewrite_does_not_run_regex_on_unrelated_instructions(monkeypatch):
    import re
    from types import SimpleNamespace
    from pcc.ir.optimization import simplifycfg
    operations = []
    class Pattern:
        def __init__(self, pattern):
            self.pattern = re.compile(pattern)
        def sub(self, replacement, text):
            operations.append(text)
            return self.pattern.sub(replacement, text)
        def search(self, text):
            operations.append(text)
            return self.pattern.search(text)
    monkeypatch.setattr(simplifycfg, "re", SimpleNamespace(compile=Pattern, escape=re.escape))
    unchanged = [f"  %v{i} = add i64 1, 2\n" for i in range(100)]
    blocks = [simplifycfg._Block("entry", unchanged + ["  br label %old\n"])]
    simplifycfg._rewrite_label_refs(blocks, "old", "new")
    assert blocks[0].lines == unchanged + ["  br label %new\n"]
    assert len(operations) == 2


def test_phi_pruning_preserves_name_prefixes_and_literals():
    from pcc.ir.optimization.simplifycfg import _Block, _prune_invalid_phi_incomings
    blocks = [_Block("entry", ["  br label %join\n"]), _Block("join", [
        "  %value = phi i64 [ 7, %entry ], [ 8, %dead ]\n",
        "  %value.suffix = add i64 %value, 1\n",
        '  call void @note(ptr c"%value") ; %value stays in comment\n',
        "  ret i64 %value.suffix\n",
    ])]
    rewritten, changed = _prune_invalid_phi_incomings(blocks)
    assert changed
    text = "".join(rewritten[1].lines)
    assert "%value.suffix = add i64 7, 1" in text
    assert 'c"%value") ; %value stays in comment' in text
    assert "ret i64 %value.suffix" in text


def test_linear_merging_reuses_predecessor_counts(monkeypatch):
    from pcc.ir.optimization import simplifycfg
    calls = []
    original = simplifycfg._predecessor_counts
    def counted(blocks):
        calls.append(len(blocks))
        return original(blocks)
    monkeypatch.setattr(simplifycfg, "_predecessor_counts", counted)
    blocks = [simplifycfg._Block(f"b{i}", [f"  br label %b{i+1}\n"]) for i in range(100)]
    blocks.append(simplifycfg._Block("b100", ["  ret i64 7\n"]))
    result, changed = simplifycfg._merge_linear_successors(blocks)
    assert changed and len(result) == 1
    assert result[0].lines == ["  ret i64 7\n"]
    assert calls == [101]


def test_text_passes_share_one_function_splitter():
    """inline, instcombine and foldselect chunk IR with simplifycfg's splitter.

    Three private copies let one pass see different function boundaries than
    the next one in the same pipeline; the text passes exchange whole-module
    text, so they must agree on where a ``define`` body ends.
    """
    from pcc.ir.optimization import foldselect, inline, instcombine, simplifycfg

    shared = simplifycfg._split_functions
    assert inline._split_functions is shared
    assert instcombine._split_functions is shared
    assert foldselect._split_functions is shared
    ir = (
        "@g = global i64 0\n"
        "define i64 @a() {\nentry:\n  ret i64 1\n}\n"
        "declare void @ext()\n"
        "define i64 @b() {\nentry:\n  ret i64 2\n}\n"
    )
    chunks = shared(ir)
    assert [is_function for is_function, _text in chunks] == [False, True, False, True]
    assert "".join(text for _is_function, text in chunks) == ir


@pytest.mark.parametrize(
    "body,expected",
    [
        # add: operands built from one base
        (["%n = xor i64 %x, -1", "%a = add i64 %x, 5", "%r = add i64 %n, %a"], ["ret i64 4"]),
        # add: an operand cancels the other
        (["%n = xor i64 %x, -1", "%r = add i64 %x, %n"], ["ret i64 -1"]),
        (["%d = sub i64 %y, %x", "%r = add i64 %x, %d"], ["ret i64 %y"]),
        # add: complement plus constant
        (["%n = xor i64 %x, -1", "%r = add i64 %n, 7"], ["%r = sub i64 6, %x", "ret i64 %r"]),
        # add: zero and reassociation with a constant
        (["%r = add i64 %x, 0"], ["ret i64 %x"]),
        (["%a = add i64 %x, 3", "%r = add i64 %a, 4"], ["%r = add i64 %x, 7", "ret i64 %r"]),
        # sub
        (["%r = sub i64 %x, %x"], ["ret i64 0"]),
        (["%a = add i64 %x, 9", "%b = add i64 %x, 4", "%r = sub i64 %a, %b"], ["ret i64 5"]),
        # mul
        (["%r = mul i64 %x, 8"], ["%r = shl i64 %x, 3", "ret i64 %r"]),
        (["%r = mul i64 %x, -1"], ["%r = sub i64 0, %x", "ret i64 %r"]),
        # xor / or / and
        (["%r = xor i64 %x, %x"], ["ret i64 0"]),
        (["%n = xor i64 %x, -1", "%r = xor i64 %n, -1"], ["ret i64 %x"]),
        (["%r = or i64 %x, -1"], ["ret i64 -1"]),
        (["%n = xor i64 %x, -1", "%r = or i64 %x, %n"], ["ret i64 -1"]),
        (["%r = and i64 %x, 0"], ["ret i64 0"]),
        (["%n = xor i64 %x, -1", "%r = and i64 %x, %n"], ["ret i64 0"]),
    ],
)
def test_instcombine_binop_peepholes_per_opcode(body, expected):
    """One executed identity for each per-opcode helper of the binop rewriter."""
    from pcc.ir.optimization.instcombine import instcombine_text

    ir = (
        "define i64 @f(i64 %x, i64 %y) {\nentry:\n"
        + "".join(f"  {line}\n" for line in body)
        + "  ret i64 %r\n}\n"
    )
    out, changed = instcombine_text(ir)
    assert changed
    assert [line.strip() for line in out.splitlines()[2:-1]] == expected
    verify_ir_text(out)

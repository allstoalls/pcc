"""Direct scalar SSA promotion, field splitting and post-pass kernel checks."""
import pytest

from pcc.backend.self_backend_indexed_codec import decode_indexed_module_file, encode_indexed_module_file
from pcc.backend.self_backend_ir import PARSED_INSTRUCTION_KINDS
from pcc.backend.self_backend_kernel import get_indexed_function_kernel
from pcc.backend.self_backend_verify import verify_parsed_module
from pcc.backend.target_objects import emit_indexed_assembly, encode_assembly_object
from pcc.frontends.python.compiled_owned_passes import run_owned_passes
from pcc.ir import ir


def _source(monkeypatch, passes, target, *, direct=True):
    for key in ("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", "PCC_DIRECT_INDEXED_KERNEL_EMIT"):
        monkeypatch.setenv(key, "1" if direct else "0")
    monkeypatch.delenv("PCC_DIRECT_INDEXED_KERNEL_VALIDATE", raising=False)
    monkeypatch.delenv("PCC_TEXT_INDEXED_KERNEL_EMIT", raising=False)
    mod = ir.Module("slots")
    mod.triple = target
    mod._direct_indexed_passes = passes
    mod._direct_indexed_decisions = []
    return mod


def _finish(source, tmp_path):
    assert all(not inst.text for func in source._functions for block in func.blocks
               for inst in block._instrs)
    direct = source.direct_indexed_module()
    assert source._direct_indexed_fallback_records == 0
    verify_parsed_module(direct)
    path = str(tmp_path / "slots.pidx")
    encode_indexed_module_file(path, direct)
    copy = decode_indexed_module_file(path)
    verify_parsed_module(copy)
    return copy


def _counts(module):
    result = {}
    for fn in module.functions:
        kernel = get_indexed_function_kernel(fn)
        for bid in range(len(kernel.block_names)):
            result["phi"] = result.get("phi", 0) + kernel.block_phi_fact(bid).second
            block = kernel.block_fact(bid)
            for i in range(block.first, block.first + block.second):
                kind = PARSED_INSTRUCTION_KINDS[kernel.instruction_metadata_by_id(i).first]
                result[kind] = result.get(kind, 0) + 1
    return result


def _diamond(mod):
    i32 = ir.IntType(32)
    pair = ir.LiteralStructType([i32, i32])
    f = ir.Function(mod, ir.FunctionType(i32, [ir.IntType(1)]), name="choose")
    entry, left, right, join = [f.append_basic_block(name) for name in ("entry", "left", "right", "join")]
    b = ir.IRBuilder(entry)
    value = b.alloca(i32, name="choice")
    fields = b.alloca(pair, name="fields")
    zero = ir.Constant(i32, 0)
    a = b.gep(fields, [zero, zero], name="first")
    a2 = b.gep(fields, [zero, zero], name="same")
    second = b.gep(fields, [zero, ir.Constant(i32, 1)], name="second")
    b.store(ir.Constant(i32, 7), a)
    b.store(ir.Constant(i32, 1), second)
    b.cbranch(f.args[0], left, right)
    b.position_at_end(left)
    b.store(ir.Constant(i32, 34), value)
    b.branch(join)
    b.position_at_end(right)
    b.store(ir.Constant(i32, 33), value)
    b.branch(join)
    b.position_at_end(join)
    first = b.add(b.load(value), b.load(a2))
    b.ret(b.add(first, b.load(second)))


@pytest.mark.parametrize("passes", [("mem2reg",), ("sroa",), ("mem2reg", "sroa")])
@pytest.mark.parametrize("target", ["arm64-apple-darwin", "aarch64-unknown-linux-gnu",
                                    "x86_64-unknown-linux-gnu", "x86_64-pc-windows-msvc"])
def test_indexed_slots_cross_target(monkeypatch, tmp_path, target, passes):
    source = _source(monkeypatch, passes, target)
    _diamond(source)
    parsed = _finish(source, tmp_path)
    counts = _counts(parsed)
    assert counts["phi"] == int("mem2reg" in passes)
    assert counts.get("alloca", 0) == int(len(passes) == 1)
    assert counts.get("gep", 0) == (0 if "sroa" in passes else 3)
    if len(passes) == 2:
        assert not any(counts.get(key) for key in ("alloca", "store", "load", "gep"))
    assert encode_assembly_object(emit_indexed_assembly(parsed, optimize=True), target)


def test_loop_existing_phi_and_call_operands(monkeypatch, tmp_path):
    mod = _source(monkeypatch, ("mem2reg",), "arm64-apple-darwin")
    i32 = ir.IntType(32)
    sink = ir.Function(mod, ir.FunctionType(i32, [i32, i32]), name="sink")
    f = ir.Function(mod, ir.FunctionType(i32, [ir.IntType(1)]), name="loop")
    entry, loop, exit_block = [f.append_basic_block(n) for n in ("entry", "loop", "exit")]
    b = ir.IRBuilder(entry)
    p = b.alloca(i32, name="number")
    q = b.alloca(i32, name="copy")
    b.store(ir.Constant(i32, 5), p)
    b.store(b.load(p), q)
    initial = b.load(q)
    b.branch(loop)
    b.position_at_end(loop)
    prior = b.phi(i32, name="prior")
    prior.add_incoming(initial, entry)
    n = b.load(p)
    next_value = b.add(n, ir.Constant(i32, 1))
    b.store(next_value, p)
    prior.add_incoming(n, loop)
    b.cbranch(f.args[0], loop, exit_block)
    b.position_at_end(exit_block)
    b.ret(b.call(sink, [prior, initial]))
    parsed = _finish(mod, tmp_path)
    counts = _counts(parsed)
    assert counts["phi"] == 2 and counts.get("alloca", 0) == 0
    assert emit_indexed_assembly(parsed, optimize=True)


@pytest.mark.parametrize("reason", ["escape", "atomic", "uninitialized", "field_escape"])
def test_unsafe_slot_keeps_original_records(monkeypatch, tmp_path, reason):
    def build(passes):
        module = _source(monkeypatch, passes, "arm64-apple-darwin")
        i32 = ir.IntType(32)
        f = ir.Function(module, ir.FunctionType(i32, []), name="probe")
        b = ir.IRBuilder(f.append_basic_block("entry"))
        if reason == "field_escape":
            pair = b.alloca(ir.LiteralStructType([i32, i32]), name="fields")
            zero = ir.Constant(i32, 0)
            p = b.gep(pair, [zero, zero])
        else:
            p = b.alloca(i32, name="kept")
        if reason == "atomic":
            b.store_atomic(ir.Constant(i32, 7), p, "release", 4)
        elif reason != "uninitialized":
            b.store(ir.Constant(i32, 7), p)
        if reason in ("escape", "field_escape"):
            save = ir.Function(module, ir.FunctionType(ir.VoidType(), [p.type]), name="save")
            b.call(save, [p])
        b.ret(b.load(p))
        return module
    for passes in ((), ("mem2reg", "sroa")):
        module = build(passes)
        kernel = _finish(module, tmp_path)
        assert _counts(kernel)["alloca"] == 1
        assert module._direct_indexed_promotions == 0
        if not passes:
            expected = (tmp_path / "slots.pidx").read_bytes()
        else:
            assert (tmp_path / "slots.pidx").read_bytes() == expected
            if reason == "escape":
                assert module._direct_indexed_decisions[0]["callee"] == "save"


@pytest.mark.parametrize("width", [76, 77])
def test_indexed_error_funnel_keeps_the_phi_budget(monkeypatch, tmp_path, width):
    source = _source(monkeypatch, ("mem2reg",), "arm64-apple-darwin")
    i1 = ir.IntType(1)
    f = ir.Function(source, ir.FunctionType(i1, [i1]), name="funnel")
    entry = f.append_basic_block("entry")
    arms = [f.append_basic_block("arm" + str(i)) for i in range(width)]
    done = f.append_basic_block("done")
    error = f.append_basic_block("error")
    b = ir.IRBuilder(entry)
    flag = b.alloca(i1, name="flag")
    b.store(ir.Constant(i1, 0), flag)
    b.branch(arms[0])
    for i, arm in enumerate(arms):
        b.position_at_end(arm)
        if i == width // 2:
            b.store(ir.Constant(i1, 1), flag)
        b.cbranch(f.args[0], error, arms[i + 1] if i + 1 < width else done)
    b.position_at_end(done)
    b.ret(ir.Constant(i1, 0))
    b.position_at_end(error)
    b.ret(b.load(flag))
    counts = _counts(_finish(source, tmp_path))
    assert counts["phi"] == (1 if width == 76 else 0)
    row, = source._direct_indexed_decisions
    assert (row["estimated_phi_operands"], row["budget"]) == (width, 76)
    assert row["decision"] == ("promoted" if width == 76 else "rejected")


@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
@pytest.mark.parametrize("flag,expected", [(0, 41), (1, 42)])
def test_indexed_field_and_branch_results_match_text_oracle(monkeypatch, tmp_path, flag, expected):
    import subprocess

    from pcc.backend.macho_exec import link_executable
    from pcc.backend.native_object import decode_packed_native_object
    from pcc.backend.self_backend_parse import parse_self_backend_module

    target = "arm64-apple-darwin"
    for mode in ("original", "text", "indexed"):
        passes = ("mem2reg", "sroa") if mode == "indexed" else ()
        mod = _source(monkeypatch, passes, target, direct=mode != "text")
        _diamond(mod)
        main = ir.Function(mod, ir.FunctionType(ir.IntType(32), []), name="main")
        b = ir.IRBuilder(main.append_basic_block("entry"))
        b.ret(b.call(mod.globals["choose"], [ir.Constant(ir.IntType(1), flag)]))
        if mode == "text":
            optimized = run_owned_passes(str(mod), ["mem2reg", "sroa"])
            parsed = parse_self_backend_module(optimized)
        else:
            parsed = _finish(mod, tmp_path)
        obj = encode_assembly_object(emit_indexed_assembly(parsed, optimize=True), target)
        exe = tmp_path / mode
        exe.write_bytes(link_executable([decode_packed_native_object(obj)]))
        exe.chmod(0o755)
        assert subprocess.run([str(exe)], timeout=10).returncode == expected


@pytest.mark.parametrize("width", [4, 16, 64])
def test_promotion_repairs_only_changed_users_during_publication(monkeypatch, tmp_path, width):
    from pcc.ir import direct_indexed_kernel as direct
    from pcc.ir.optimization import indexed_slots as slots

    successors = []
    patched = []
    original_successors = direct._direct_successors
    original_patch = slots._patch_operands

    def observe_edges(builder, function, bid, names, end):
        successors.append(bid)
        return original_successors(builder, function, bid, names, end)

    def observe_patch(builder, rid, meta, terminator, replacements):
        patched.append((PARSED_INSTRUCTION_KINDS[meta.first], terminator))
        return original_patch(builder, rid, meta, terminator, replacements)

    monkeypatch.setattr(direct, "_direct_successors", observe_edges)
    monkeypatch.setattr(slots, "_patch_operands", observe_patch)
    mod = _source(monkeypatch, ("mem2reg",), "arm64-apple-darwin")
    ty = ir.IntType(32)
    sink = ir.Function(mod, ir.FunctionType(ty, [ty] * 6), name="sink")
    f = ir.Function(mod, ir.FunctionType(ty, [ty, ty]), name="caller")
    # Layout order differs from dominance order. The use block has no
    # inserted or deleted records and still needs both payload repairs.
    entry, use, define = [f.append_basic_block(n) for n in ("entry", "use", "define")]
    b = ir.IRBuilder(entry)
    a, c = b.alloca(ty, name="a"), b.alloca(ty, name="c")
    b.store(f.args[0], a)
    b.store(ir.Constant(ty, 7), c)
    b.branch(define)
    b.position_at_end(define)
    value, constant = b.load(a), b.load(c)
    b.branch(use)
    b.position_at_end(use)
    for _ in range(width):
        b.add(f.args[0], f.args[1])
    b.call(sink, [f.args[1], constant, value, constant, value, f.args[1]])
    b.ret(constant)
    result = _finish(mod, tmp_path)
    assert sorted(successors) == [0, 1, 2]
    assert patched == [("call", False), ("ret", True)]
    kernel = get_indexed_function_kernel(result.functions[0])
    block = kernel.block_id("use")
    assert kernel.terminator_use_count(block) == 0
    assert kernel.instruction_use_count(block, width) == 4
    uses = [kernel.instruction_use_id(block, width, i) for i in range(4)]
    assert uses == [1, 0, 0, 1]
    assert emit_indexed_assembly(result, optimize=True)

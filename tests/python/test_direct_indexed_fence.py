"""A fence keeps a structured record, so its function never needs IR text."""
import pytest

from pcc.backend import BackendUnavailable
from pcc.backend.self_backend_dispatch import emit_self_asm
from pcc.backend.self_backend_indexed_codec import (
    decode_indexed_module_file,
    encode_indexed_module_file,
)
from pcc.backend.self_backend_kernel import get_indexed_function_kernel
from pcc.backend.self_backend_parse import parse_self_backend_module
from pcc.backend.self_backend_verify import verify_parsed_module
from pcc.backend.target_objects import emit_indexed_assembly, encode_assembly_object
from pcc.ir import ir

TARGETS = ("aarch64-apple-darwin", "aarch64-unknown-linux-gnu", "x86_64-unknown-linux-gnu")


def _module(monkeypatch, target, ordering, *, direct=True):
    for name in ("CAPTURE", "EMIT"):
        monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_" + name, "1" if direct else "0")
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK", "1")
    module = ir.Module(name="fence")
    module.triple = target
    i64 = ir.IntType(64)
    function = ir.Function(module, ir.FunctionType(i64, [i64.as_pointer(), i64]), name="publish")
    builder = ir.IRBuilder(function.append_basic_block("entry"))
    builder.store(function.args[1], function.args[0])
    builder.fence(ordering)
    builder.ret(builder.load(function.args[0], name="value"))
    return module


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("ordering", ["acquire", "release", "acq_rel", "seq_cst"])
def test_fence_capture_matches_text(monkeypatch, tmp_path, target, ordering):
    text = str(_module(monkeypatch, target, ordering, direct=False))
    source = _module(monkeypatch, target, ordering)
    assert not any(record.text for record in source.functions[0].blocks[0]._instrs)
    direct = source.direct_indexed_module()
    assert source._direct_indexed_fallback_records == 0
    parsed = parse_self_backend_module(text)
    path = tmp_path / "fence.pidx"
    encode_indexed_module_file(str(path), direct)
    decoded = decode_indexed_module_file(str(path))
    expected = encode_assembly_object(emit_self_asm(text), target)
    for module in (direct, parsed, decoded):
        verify_parsed_module(module)
        record = get_indexed_function_kernel(module.functions[0]).diagnostic_instruction(0, 1)
        assert (record.kind, record.data) == ("fence", (ordering,))
    for module in (direct, decoded):
        assert encode_assembly_object(emit_indexed_assembly(module, optimize=False), target) == expected


@pytest.mark.parametrize("ordering,scope", [("monotonic", None), ("seq_cst", "singlethread")])
def test_fence_capture_rejects_what_the_text_parser_rejects(monkeypatch, ordering, scope):
    module = _module(monkeypatch, TARGETS[0], "seq_cst")
    builder = ir.IRBuilder(module.functions[0].append_basic_block("extra"))
    with pytest.raises(BackendUnavailable, match="fence"):
        builder.fence(ordering, scope)

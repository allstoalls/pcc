"""Only validated private host metadata can replace decoded dictionaries."""
import pytest

from pcc.backend.arm64_encode import EncodeError
from pcc.backend.self_backend_aarch64_fragments import AArch64EmissionFragments
from pcc.backend.self_backend_aarch64_typed_pass_context import TypedPassContext, _exact_host_headers
from pcc.backend.self_backend_aarch64_typed_peepholes import _Pass
from pcc.backend.self_backend_aarch64_typed_cfg import _branch, _local, _boundary

def test_validated_dense_instruction_does_not_retain_negative_cache(monkeypatch):
    monkeypatch.delenv("PCC_DEBUG_AARCH64_VERIFY_EACH", raising=False)
    fragments = AArch64EmissionFragments(capture_semantics=True)
    try:
        span = fragments.new_fragment()
        for _ in range(100):
            fragments.append_nop(span)
        fragments.append_label(span, "L_target")
        fragments.append_branch(span, "b", "L_target")
        sem = fragments.semantics
        ctx = TypedPassContext(fragments, sem)
        assert ctx.host_headers is sem.headers._values
        for rid in range(100):
            assert ctx.opcode(rid) == "nop"
            assert _branch(ctx, rid) is None
            assert _local(ctx, rid) is None
            assert not _boundary(ctx, rid)
        assert not fragments.decoded_opcodes
        assert not fragments.decoded_branches
        assert not fragments.decoded_local_labels
        assert not fragments.decoded_boundaries
        assert _local(ctx, 100) == fragments.symbol_ids["L_target"]
        assert _boundary(ctx, 100)
        assert _branch(ctx, 101) == ("b", fragments.symbol_ids["L_target"])
        p = _Pass(fragments, sem, span)
        try:
            assert p.host_headers is sem.headers._values
            assert p.op(0) == "nop"
            assert p.op(100) == ""
            assert p.op(101) == "b"
            assert not fragments.decoded_opcodes
        finally:
            p.close()
        # Fresh replacements do not belong to an earlier pass's proof.
        rid = ctx.emit("nop", [])
        assert rid == 102 and ctx.opcode(rid) == "nop"
    finally:
        fragments.close()

def test_debug_and_incomplete_header_proofs_remain_ineligible(monkeypatch):
    monkeypatch.setenv("PCC_DEBUG_AARCH64_VERIFY_EACH", "1")
    fragments = AArch64EmissionFragments(capture_semantics=True)
    try:
        span = fragments.new_fragment()
        fragments.append_nop(span)
        ctx = TypedPassContext(fragments, fragments.semantics)
        assert ctx.host_headers is None
        fragments.semantics.headers.set_unchecked(0, 0)
        with pytest.raises(EncodeError):
            ctx.opcode(0)
    finally:
        fragments.close()
    monkeypatch.delenv("PCC_DEBUG_AARCH64_VERIFY_EACH")
    fragments = AArch64EmissionFragments(capture_semantics=True)
    try:
        span = fragments.new_fragment()
        fragments.append_nop(span)
        assert _exact_host_headers(fragments, fragments.semantics, 1) is None
        ctx = TypedPassContext(fragments, fragments.semantics)
        assert ctx.host_headers is not None
        assert _exact_host_headers(fragments, fragments.semantics, 2) is None
    finally:
        fragments.close()

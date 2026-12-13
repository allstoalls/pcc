"""Observe real indexed production dispatch without changing source callbacks.

The canonical arm withholds only the private owner capability; both arms run
actual optimized indexed transport. No verify_each or monkeypatch fallback is
used to simulate the fast arm.
"""
import hashlib
import os
import sys
from pathlib import Path

import pytest

from pcc.backend import BackendUnavailable
from pcc.backend import self_backend_aarch64_darwin as arm
from pcc.backend import self_backend_aarch64_frame as frame
from pcc.backend import self_backend_aarch64_host_flat_sequence as flat
from pcc.backend.native_object import encode_native_object_from_sections
from pcc.backend.self_backend_indexed_codec import (
    decode_indexed_module_file, encode_indexed_module_file,
)
from pcc.backend.self_backend_kernel import get_indexed_function_kernel
from pcc.backend.self_backend_parse import parse_self_backend_module
from pcc.backend.self_backend_verify import verify_parsed_module
from tests.python.test_precise_stackmap_abi import _stale_managed_ssa_ir


pytestmark = pytest.mark.usefixtures("precise_stackmap_tables")


PLAN_FIELDS = ("function_name", "function_id", "frame_size", "end_label",
               "records", "block_entry_labels", "instruction_suffix_labels",
               "terminator_prefix_labels", "target")
PACKED_LANES = ("scalars", "spans", "location_scalars", "location_group_spans",
                "reload_scalars", "entry_routes", "suffix_routes",
                "terminator_routes", "entry_route_spans", "suffix_route_spans",
                "terminator_route_spans")
PACKED_FIELDS = ("labels", "exceptional_blocks", "block_names",
                 "location_group_keys", "location_identity_index",
                 "location_content_index")


def _freeze(value):
    if isinstance(value, list):
        return tuple(_freeze(v) for v in value)
    if isinstance(value, tuple):
        return tuple(_freeze(v) for v in value)
    if isinstance(value, dict):
        return tuple(sorted((_freeze(key), _freeze(v)) for key, v in value.items()))
    return value


def _emitted_plan(func, plan):
    packed = plan.packed_records
    kernel = get_indexed_function_kernel(func)
    assert not func.blocks and func.indexed_slot_projection and packed is not None
    return (
        tuple(_freeze(getattr(plan, name)) for name in PLAN_FIELDS),
        tuple(tuple(getattr(packed, name).diagnostic_values()) for name in PACKED_LANES),
        tuple(_freeze(getattr(packed, name)) for name in PACKED_FIELDS),
        tuple(kernel.slot_scalars.diagnostic_values()),
        tuple((i, kernel.alloca_offset(i), kernel.alloca_type_id(i))
              for i in range(len(kernel.value_names)) if kernel.alloca_offset(i) >= 0),
        tuple(func.aarch64_reload_slot_offsets),
    )


def _native_object(pidx, *, canonical=False):
    """Copy plans at the actual emitter entry, before table retirement."""
    mon = sys.monitoring
    tool = 4
    event = mon.events
    original = (arm._emit_function, flat.initialize_private_packed_lanes,
                flat.flat_publication_ids, frame.try_remap_owned_stack_map_plan)
    codes = tuple(f.__code__ for f in original)
    plans = {}
    admissions = [0, 0, 0]
    def on_start(code, offset):
        f = sys._getframe(1)
        func = f.f_locals["func"]
        plan = f.f_locals["stack_map_plan"]
        sink = f.f_locals["native_sink"]
        assert sink is not None and not sink.fragments.semantics.verify_each
        assert func.name not in plans
        plans[func.name] = _emitted_plan(func, plan)
    def on_return(code, offset, value):
        if code is codes[1] and value is True:
            admissions[0] += 1
        elif code is codes[2] and value is not None:
            admissions[1] += 1
        elif code is codes[3] and value is not None:
            admissions[2] += 1
    assert flat.flat_methods_stable() and flat._packed_projection_stable()
    mon.use_tool_id(tool, "AArch64 production differential")
    try:
        mon.register_callback(tool, event.PY_START, on_start)
        mon.register_callback(tool, event.PY_RETURN, on_return)
        mon.set_local_events(tool, codes[0], event.PY_START)
        for code in codes[1:]:
            mon.set_local_events(tool, code, event.PY_RETURN)
        module = decode_indexed_module_file(str(pidx))
        if canonical:
            result = arm.emit_aarch64_darwin_indexed_transport(
                module, optimize=True, structured_instructions=True,
                _canonical_differential=True,
            )
        else:
            # This is the real default call, not a test-only alternate fast arm.
            result = arm.emit_aarch64_darwin_indexed_transport(
                module, optimize=True, structured_instructions=True,
            )
        sections, undefined = result.assemble_sections()
        assert any(section.sectname == "__pcc_stackmaps" and section.data for section in sections)
        obj = encode_native_object_from_sections(sections, undefined=undefined)
        if result.encoded_line_records is not None:
            result.encoded_line_records.close()
        assert result.native_finalized
        counts = (result.direct_instruction_count, result.structured_instruction_count,
                  result.structured_call_count, result.structured_move_count,
                  result.structured_unscaled_count, result.native_fragment_record_count,
                  result.fallback_instruction_count)
    finally:
        for code in codes:
            mon.set_local_events(tool, code, 0)
        mon.free_tool_id(tool)
    assert flat.flat_methods_stable() and flat._packed_projection_stable()
    return obj, counts, plans, admissions


def assert_indexed_production_differential(pidx, min_functions):
    default = _native_object(pidx)
    canonical = _native_object(pidx, canonical=True)
    assert len(default[2]) >= min_functions
    assert default[3][0] == 1 and default[3][1] == 1 and default[3][2] > 0, default[3]
    assert canonical[3] == [0, 0, 0], canonical[3]
    assert default[1] == canonical[1]
    assert default[2].keys() == canonical[2].keys()
    for name in default[2]:
        assert default[2][name] == canonical[2][name], name
    assert default[0] == canonical[0]
    return {"pidx_sha256": hashlib.file_digest(pidx.open("rb"), "sha256").hexdigest(),
            "pco_sha256": hashlib.sha256(default[0]).hexdigest(),
            "functions": len(default[2]), "counts": list(default[1]),
            "default_admissions": default[3], "reference_admissions": canonical[3]}


def _generated_source(count):
    # Two different whole frame shapes: repeated root-derived relocation
    # and diverging root state at a CFG join. Each function has a unique
    # symbol and observable derived displacement. Real frontend IR format,
    # not mocked planner output.
    seed = _stale_managed_ssa_ir("arm64-apple-darwin")
    prefix, body = seed.split("define void @refresh", 1)
    prefix += "\n@pair_frame_map = internal constant i32 2\n"
    branch = """define void @branch(ptr %obj, i1 %choose) {
entry:
  %roots = alloca [2 x ptr], align 8
  %other = getelementptr i8, ptr %roots, i64 8
  store ptr null, ptr %roots
  store ptr null, ptr %other
  call void @pcc_gc_frame_enter(ptr @pair_frame_map, ptr %roots)
  br i1 %choose, label %left, label %right
left:
  store ptr %obj, ptr %roots
  br label %join
right:
  store ptr %obj, ptr %other
  br label %join
join:
  call void @pcc_thread_safepoint()
  call void @pcc_gc_frame_leave(ptr %roots)
  ret void
}
"""
    functions = []
    for i in range(count):
        if i % 2:
            functions.append(branch.replace("@branch(", "@branch_" + str(i) + "("))
        else:
            functions.append("define void @refresh_" + str(i) + body.replace(
                "ptr %before, i64 24", "ptr %before, i64 " + str(8 * (i % 11 + 1))))
    return prefix + "\n" + "\n".join(functions) + "\n"


@pytest.mark.parametrize("optimize,structured", [(False, True), (True, False), (False, False)])
def test_canonical_differential_rejects_wrong_entry(optimize, structured):
    module = parse_self_backend_module(_generated_source(2))
    with pytest.raises(BackendUnavailable, match="canonical differential requires"):
        arm.emit_aarch64_darwin_indexed_transport(
            module, optimize=optimize, structured_instructions=structured,
            _canonical_differential=True,
        )


def test_generated_222_function_indexed_production_differential(tmp_path, monkeypatch):
    source = _generated_source(222)
    parsed = parse_self_backend_module(source)
    verify_parsed_module(parsed)
    pidx = tmp_path / "generated-production.pidx"
    encode_indexed_module_file(str(pidx), parsed)
    host = assert_indexed_production_differential(pidx, 222)
    # Run the arena ownership path on the same input and check it against
    # both the unchanged canonical rebuild and the host list projection.
    from types import SimpleNamespace
    monkeypatch.setattr(frame, "sys", SimpleNamespace(implementation=SimpleNamespace(name="pcc")))
    assert assert_indexed_production_differential(pidx, 222) == host


@pytest.mark.integration
@pytest.mark.pcc_gate(env="PCC_AARCH64_DIFFERENTIAL_PIDX")
def test_frozen_real_compiler_indexed_production_differential():
    # CI or local replay can supply an independently captured complete
    # production frontend input; the digest is required, never inferred.
    path = os.environ.get("PCC_AARCH64_DIFFERENTIAL_PIDX")
    expected = os.environ.get("PCC_AARCH64_DIFFERENTIAL_SHA256")
    pidx = Path(path)
    assert expected and hashlib.file_digest(pidx.open("rb"), "sha256").hexdigest() == expected
    assert_indexed_production_differential(pidx, 222)

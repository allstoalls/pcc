"""Real device boundary for the first structured scalar-to-kernel lowering."""

import pytest

from pcc.ir.structured.kernel import lower_fill
from pcc.ir.structured.model import Builder
from pcc.ir.structured.passes import run
from pcc.kernel_ir.cpu_reference import execute_static_fill_reference
from pcc.kernel_ir.hmm_fence import PccBufferHandle, PccPackedArgs
from pcc.kernel_ir.metal_finalize import emit_metal_source
from pcc.kernel_ir.metal_source_runtime import (
    STATUS_SOURCE_RUNTIME_PACKAGE_EXECUTED,
    run_metal_source_runtime_package,
)


@pytest.mark.pcc_gate(probe="metal")
def test_folded_integer_fill_device_readback(tmp_path):
    b = Builder()
    expression = b.finish(b.binary("mul", b.literal("i32", 6), b.literal("i32", 7)))
    folded, events = run(expression, ("fold-constants",))
    assert events[0].changed
    module = lower_fill(folded, (2, 3))
    reference = execute_static_fill_reference(module)
    assert reference.outputs["out"] == ((42, 42, 42),) * 2
    args = PccPackedArgs(launch_device="metal:0")
    args.add_buffer(PccBufferHandle(nbytes=24, dtype="i32", device="metal:0"))
    result = run_metal_source_runtime_package(
        module, args, tmp_path, metal_source=emit_metal_source(module),
        input_matrices={}, cpu_reference=reference, output_name="out", timeout=60,
    )
    data = result.to_dict()
    assert result.status == STATUS_SOURCE_RUNTIME_PACKAGE_EXECUTED, data
    assert data["runtime_launch_executed"] and data["invocation"]["fence_completed"]
    assert data["cpu_comparison"]["status"] == "metal_cpu_oracle_match"
    assert data["cpu_comparison"]["max_abs_error"] == 0.0
    assert data["allocations_released"]

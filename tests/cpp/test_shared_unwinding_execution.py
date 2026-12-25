"""Actual owned Linux C/C++ boundary, not a host ABI substitute."""

import signal

import pytest

from tests.cpp.owned_execution import (
    TARGET, Execution, assert_exact, compile_host_cpp, run_executable, write_host_executable,
)


C_BRIDGE = """
static volatile int marker;
void pcc_test_c_bridge(void (*callback)(void)) {
    marker = 1;
    callback();
    marker = 2;
}
"""
CPP_SOURCE = """
extern "C" void pcc_test_c_bridge(void (*callback)(void));
void raise_value() { throw 42; }
int cpp_test_entry() {
    try { pcc_test_c_bridge(raise_value); }
    catch (int) { return 43; }
    return 42;
}
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_shared_unwinder_stops_at_unmarked_owned_c_frame(tmp_path, monkeypatch):
    """A genuine C caller is not allowed to enter the C++ handler.

    Compile the C bridge with the owned C frontend, not as a C++ TU or a
    handwritten exception implementation. The volatile store after the
    callback ensures it cannot become a tail call. The existing static
    runtime's abort traps (SIGILL), not libc abort's SIGABRT convention.
    """
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.c.evaluator.c_evaluator import compile_support_unit
    from tests.cpp import static_runtime

    bridge = compile_support_unit("c_bridge.c", C_BRIDGE, TARGET)
    bridge_ir = bridge[1]
    assert bridge_ir.count("store volatile i32") == 2
    assert "llvm.pcc.unwind.site" not in bridge_ir
    assert "llvm.pcc.unwind.landing" not in bridge_ir
    bridge_object = emit_owned_object(bridge_ir, TARGET)
    runtime_objects = static_runtime.runtime_objects

    def with_c_frame(target, ir_texts):
        assert target == TARGET
        return [*runtime_objects(target, ir_texts), bridge_object]

    monkeypatch.setattr(static_runtime, "runtime_objects", with_c_frame)
    artifact = compile_host_cpp((("foreign.cpp", CPP_SOURCE),))
    assert any("llvm.pcc.unwind.landing" in text for text in artifact.ir)
    binary = tmp_path / "owned"
    write_host_executable(artifact, binary)
    assert_exact(run_executable(binary), Execution(-signal.SIGILL, b"", b""))

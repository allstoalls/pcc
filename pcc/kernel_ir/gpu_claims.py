"""GPU claim-level helpers for Kernel IR hardware gates.

These helpers keep GPU evidence mode-labeled. They do not execute kernels; they
classify already-produced package/runtime results so tests and task-board
evidence cannot accidentally treat source emission, ABI packing, runtime-source
execution and pcc1 execution as the same claim.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import Any

from pcc.kernel_ir.metal_source_runtime import (
    STATUS_SKIPPED_WITH_REASON,
    STATUS_SOURCE_RUNTIME_INVOKED,
    STATUS_SOURCE_RUNTIME_INVOCATION_ABI_VALIDATED,
    STATUS_SOURCE_RUNTIME_PACKAGE_ABI_VALIDATED,
    STATUS_SOURCE_RUNTIME_PACKAGE_EXECUTED,
)
from pcc.kernel_ir.metal_invoke import STATUS_BRIDGE_INVOKED


STATUS_PCC1_METAL_LAUNCHER_EXECUTED = "pcc1_metal_launcher_executed"


class GpuClaimError(ValueError):
    """A GPU result violates pcc claim hygiene."""


class GpuClaimLevel(IntEnum):
    """Durable GPU evidence levels from docs/design/pcc-gpu-next-work.md."""

    GPU_LEVEL_0_METADATA = 0
    GPU_LEVEL_1_SOURCE = 1
    GPU_LEVEL_2_ARTIFACT = 2
    GPU_LEVEL_3_RUNTIME_ABI = 3
    GPU_LEVEL_4_DEVICE_RESULT = 4
    GPU_LEVEL_5_PCC1_NATIVE = 5


@dataclass(frozen=True)
class GpuClaimEvidence:
    """Mode-labeled evidence for one GPU primitive."""

    primitive: str
    level: GpuClaimLevel
    status: str
    proven: bool
    reason: str = ""
    runtime_launch_executed: bool = False
    runtime_source_compiled: bool = False
    fence_completed: bool = False
    cpu_oracle_matched: bool = False
    metallib_produced: bool = False
    pcc1_native_executed: bool = False
    whole_program_gpu: bool = False

    @property
    def device_result_proven(self) -> bool:
        return self.proven and self.level >= GpuClaimLevel.GPU_LEVEL_4_DEVICE_RESULT

    def to_dict(self) -> dict[str, Any]:
        return {
            "primitive": self.primitive,
            "level": self.level.name,
            "level_value": int(self.level),
            "status": self.status,
            "proven": self.proven,
            "reason": self.reason,
            "runtime_launch_executed": self.runtime_launch_executed,
            "runtime_source_compiled": self.runtime_source_compiled,
            "fence_completed": self.fence_completed,
            "cpu_oracle_matched": self.cpu_oracle_matched,
            "metallib_produced": self.metallib_produced,
            "pcc1_native_executed": self.pcc1_native_executed,
            "whole_program_gpu": self.whole_program_gpu,
        }


def _nested(data: dict[str, Any], name: str) -> dict[str, Any]:
    value = data.get(name)
    return value if isinstance(value, dict) else {}


def classify_metal_source_runtime_package_result(
    primitive: str,
    result: Any,
) -> GpuClaimEvidence:
    """Classify a runtime-source Metal package result by GPU claim level.

    A runtime-source package reaches ``GPU_LEVEL_4_DEVICE_RESULT`` only when a
    non-injected bridge call compiled source at runtime, submitted a command
    buffer, completed the fence, read device output back, and matched a CPU
    oracle. It never claims pcc1.
    """

    data = result.to_dict() if hasattr(result, "to_dict") else dict(result)
    if bool(data.get("whole_program_gpu")):
        raise GpuClaimError("GPU evidence must not claim whole-program GPU execution")

    finalize = _nested(data, "finalize")
    invocation = _nested(data, "invocation")
    comparison = _nested(data, "cpu_comparison")
    source_bridge = _nested(data, "source_bridge")
    status = str(data.get("status") or "")
    reason = str(data.get("reason") or "")
    metallib_produced = bool(finalize.get("metallib_produced"))

    if status == STATUS_SKIPPED_WITH_REASON:
        return GpuClaimEvidence(
            primitive=primitive,
            level=GpuClaimLevel.GPU_LEVEL_0_METADATA,
            status=status,
            proven=False,
            reason=reason or "GPU hardware/runtime was unavailable.",
            metallib_produced=metallib_produced,
        )

    runtime_launch_executed = bool(data.get("runtime_launch_executed"))
    runtime_source_compiled = bool(data.get("runtime_source_compiled"))
    fence_completed = bool(invocation.get("fence_completed"))
    cpu_oracle_matched = comparison.get("status") == "metal_cpu_oracle_match"
    bridge_called = bool(invocation.get("bridge_function_called"))
    bridge_status = str(invocation.get("status") or "")

    if (
        status == STATUS_SOURCE_RUNTIME_PACKAGE_EXECUTED
        and bridge_status == STATUS_SOURCE_RUNTIME_INVOKED
        and runtime_launch_executed
        and runtime_source_compiled
        and fence_completed
        and cpu_oracle_matched
    ):
        return GpuClaimEvidence(
            primitive=primitive,
            level=GpuClaimLevel.GPU_LEVEL_4_DEVICE_RESULT,
            status=status,
            proven=True,
            reason=reason,
            runtime_launch_executed=True,
            runtime_source_compiled=True,
            fence_completed=True,
            cpu_oracle_matched=True,
            metallib_produced=metallib_produced,
        )

    if status == STATUS_SOURCE_RUNTIME_PACKAGE_ABI_VALIDATED or (
        bridge_called and bridge_status == STATUS_SOURCE_RUNTIME_INVOCATION_ABI_VALIDATED
    ):
        return GpuClaimEvidence(
            primitive=primitive,
            level=GpuClaimLevel.GPU_LEVEL_3_RUNTIME_ABI,
            status=status,
            proven=True,
            reason=reason,
            runtime_launch_executed=False,
            runtime_source_compiled=False,
            fence_completed=fence_completed,
            metallib_produced=metallib_produced,
        )

    if source_bridge.get("library_path") or source_bridge.get("object_path"):
        return GpuClaimEvidence(
            primitive=primitive,
            level=GpuClaimLevel.GPU_LEVEL_2_ARTIFACT,
            status=status,
            proven=True,
            reason=reason,
            metallib_produced=metallib_produced,
        )

    if finalize.get("metal_source_produced"):
        return GpuClaimEvidence(
            primitive=primitive,
            level=GpuClaimLevel.GPU_LEVEL_1_SOURCE,
            status=status,
            proven=True,
            reason=reason,
            metallib_produced=metallib_produced,
        )

    return GpuClaimEvidence(
        primitive=primitive,
        level=GpuClaimLevel.GPU_LEVEL_0_METADATA,
        status=status,
        proven=False,
        reason=reason or "result did not prove source, artifact, ABI, or device output",
        metallib_produced=metallib_produced,
    )


def classify_pcc1_native_gpu_result(
    primitive: str,
    result: Any,
) -> GpuClaimEvidence:
    """Classify a pcc1-native Metal launcher proof by GPU claim level.

    ``GPU_LEVEL_5_PCC1_NATIVE`` requires a pcc1-built no-libpython process to
    run the same launcher path that already proves a Level-4 device result.
    A plain Level-4 runtime-source package result is intentionally not enough.
    """

    data = result.to_dict() if hasattr(result, "to_dict") else dict(result)
    if bool(data.get("whole_program_gpu")):
        raise GpuClaimError("GPU evidence must not claim whole-program GPU execution")

    status = str(data.get("status") or "")
    reason = str(data.get("reason") or "")
    if status == STATUS_SKIPPED_WITH_REASON:
        return GpuClaimEvidence(
            primitive=primitive,
            level=GpuClaimLevel.GPU_LEVEL_0_METADATA,
            status=status,
            proven=False,
            reason=reason or "pcc1-native Metal launcher proof was unavailable.",
        )

    finalize = _nested(data, "finalize")
    invocation = _nested(data, "invocation")
    comparison = _nested(data, "cpu_comparison")
    metallib_produced = bool(finalize.get("metallib_produced"))
    runtime_launch_executed = bool(data.get("runtime_launch_executed"))
    runtime_source_compiled = bool(data.get("runtime_source_compiled"))
    fence_completed = bool(invocation.get("fence_completed"))
    cpu_oracle_matched = comparison.get("status") == "metal_cpu_oracle_match"
    bridge_status = str(invocation.get("status") or "")
    runtime_source_device_result = (
        runtime_launch_executed
        and runtime_source_compiled
        and fence_completed
        and cpu_oracle_matched
        and bridge_status == STATUS_SOURCE_RUNTIME_INVOKED
    )
    metallib_device_result = (
        runtime_launch_executed
        and metallib_produced
        and not runtime_source_compiled
        and fence_completed
        and cpu_oracle_matched
        and bridge_status == STATUS_BRIDGE_INVOKED
    )
    device_result = runtime_source_device_result or metallib_device_result

    pcc1_native_executed = bool(data.get("pcc1_native_executed"))
    pcc1_no_libpython = bool(data.get("pcc1_no_libpython"))
    same_launcher_path = bool(data.get("same_launcher_path"))
    pcc1_returncode = data.get("pcc1_returncode")
    if (
        status == STATUS_PCC1_METAL_LAUNCHER_EXECUTED
        and device_result
        and pcc1_native_executed
        and pcc1_no_libpython
        and same_launcher_path
        and pcc1_returncode == 0
    ):
        return GpuClaimEvidence(
            primitive=primitive,
            level=GpuClaimLevel.GPU_LEVEL_5_PCC1_NATIVE,
            status=status,
            proven=True,
            reason=reason,
            runtime_launch_executed=True,
            runtime_source_compiled=runtime_source_compiled,
            fence_completed=True,
            cpu_oracle_matched=True,
            metallib_produced=metallib_produced,
            pcc1_native_executed=True,
        )

    if device_result:
        return GpuClaimEvidence(
            primitive=primitive,
            level=GpuClaimLevel.GPU_LEVEL_4_DEVICE_RESULT,
            status=status,
            proven=True,
            reason=reason or "device result did not include pcc1-native launcher proof",
            runtime_launch_executed=True,
            runtime_source_compiled=runtime_source_compiled,
            fence_completed=True,
            cpu_oracle_matched=True,
            metallib_produced=metallib_produced,
            pcc1_native_executed=pcc1_native_executed,
        )

    return GpuClaimEvidence(
        primitive=primitive,
        level=GpuClaimLevel.GPU_LEVEL_0_METADATA,
        status=status,
        proven=False,
        reason=reason or "result did not prove pcc1-native GPU launcher execution",
        metallib_produced=metallib_produced,
        pcc1_native_executed=pcc1_native_executed,
    )


def require_device_result_or_skip(
    evidence: GpuClaimEvidence,
    *,
    strict: bool = False,
) -> GpuClaimEvidence:
    """Accept a skip by default, but require level 4 when strict is enabled."""

    if evidence.device_result_proven:
        return evidence
    if evidence.status == STATUS_SKIPPED_WITH_REASON and not strict:
        return evidence
    raise GpuClaimError(
        f"{evidence.primitive} did not prove GPU_LEVEL_4_DEVICE_RESULT: "
        f"{evidence.to_dict()}"
    )


def require_pcc1_native_or_skip(
    evidence: GpuClaimEvidence,
    *,
    strict: bool = False,
) -> GpuClaimEvidence:
    """Accept a mode-labeled skip, but never accept Level 4 as Level 5."""

    if evidence.proven and evidence.level >= GpuClaimLevel.GPU_LEVEL_5_PCC1_NATIVE:
        return evidence
    if evidence.status == STATUS_SKIPPED_WITH_REASON and not strict:
        return evidence
    raise GpuClaimError(
        f"{evidence.primitive} did not prove GPU_LEVEL_5_PCC1_NATIVE: "
        f"{evidence.to_dict()}"
    )


__all__ = [
    "GpuClaimError",
    "GpuClaimEvidence",
    "GpuClaimLevel",
    "STATUS_PCC1_METAL_LAUNCHER_EXECUTED",
    "classify_metal_source_runtime_package_result",
    "classify_pcc1_native_gpu_result",
    "require_device_result_or_skip",
    "require_pcc1_native_or_skip",
]

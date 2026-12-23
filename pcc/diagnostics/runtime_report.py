"""Report runtime source policy, not the results of a build or benchmark.

The same target inventory and inlining selector used by the owned runtime
builder drive this report. Historical collector names are not selectable
runtime modes. A listed source, test, or CI workflow is a reference only:
the report does not build, link, run, or qualify any target.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Capability:
    name: str
    status: str
    summary: str
    evidence: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()

    def to_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "status": self.status,
            "summary": self.summary,
            "evidence": list(self.evidence),
            "missing": list(self.missing),
        }


@dataclass(frozen=True)
class OptimizationPolicy:
    name: str
    available: bool
    default_enabled: bool
    disabled_or_missing_reason: str | None
    source_references: tuple[str, ...]
    scope: str
    distinction: str = "shared-policy"

    def to_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "available": self.available,
            "default_enabled": self.default_enabled,
            "disabled_or_missing_reason": self.disabled_or_missing_reason,
            "scope": self.scope,
            "distinction": self.distinction,
            "source_references": list(self.source_references),
            "artifact_emitted": "unknown",
            "native_correctness": "not-run",
            "benchmark_measured": "not-run",
        }


@dataclass(frozen=True)
class TargetPolicy:
    target: str
    platform: str
    modules: tuple[str, ...]
    target_specific_modules: tuple[str, ...]
    cross_module_inline: bool
    waitset_default: str
    owned_object_format: str
    source_references: tuple[str, ...]
    test_references: tuple[str, ...]
    optimizations: tuple[OptimizationPolicy, ...]
    optimization_gaps: tuple[str, ...] = ()

    def to_json(self) -> dict[str, Any]:
        return {
            "target": self.target,
            "platform": self.platform,
            "qualification": "not-evaluated",
            "artifact_emitted": "unknown",
            "native_correctness": "not-run",
            "benchmark_measured": "not-run",
            "runtime_module_count": len(self.modules),
            "runtime_modules": list(self.modules),
            "target_specific_modules": list(self.target_specific_modules),
            "cross_module_inline": self.cross_module_inline,
            "waitset_default": self.waitset_default,
            "owned_object_format": self.owned_object_format,
            "source_references": list(self.source_references),
            "test_references": list(self.test_references),
            "optimization_gaps": list(self.optimization_gaps),
            "optimizations": [row.to_json() for row in self.optimizations],
        }


@dataclass(frozen=True)
class RuntimeReport:
    schema: str = "pcc.diagnostics.runtime_report.v2"
    capabilities: tuple[Capability, ...] = field(default_factory=tuple)
    environment: dict[str, str] = field(default_factory=dict)
    source_codegen_identity: str = "unknown"
    common_runtime_modules: tuple[str, ...] = ()
    targets: tuple[TargetPolicy, ...] = ()
    archive_evidence: dict[str, Any] | None = None

    def to_json(self) -> dict[str, Any]:
        payload = {
            "schema": self.schema,
            "basis": "source-policy",
            "source_codegen_identity": self.source_codegen_identity,
            "identity_scope": "current source codegen checksum; not an emitted artifact identity",
            "qualification": "not-evaluated",
            "measurement": "not-run",
            "environment": dict(sorted(self.environment.items())),
            "environment_scope": "requests/defaults only; not an admitted archive configuration",
            "source_defaults": {"threads": True, "refcount": "atomic", "collector_count": 1},
            "inventory_scope": "ordinary threaded runtime; GC-stress-only module excluded",
            "common_runtime_module_count": len(self.common_runtime_modules),
            "common_runtime_modules": list(self.common_runtime_modules),
            "targets": [target.to_json() for target in self.targets],
            "capabilities": [cap.to_json() for cap in self.capabilities],
        }
        if self.archive_evidence is not None:
            payload["archive_evidence"] = self.archive_evidence
            if self.archive_evidence["source_status"] == "current-source":
                for target in payload["targets"]:
                    if target["target"] == self.archive_evidence["target"]:
                        target["artifact_emitted"] = "verified-pinned-archive"
        return payload

    def format_json(self) -> str:
        return json.dumps(self.to_json(), indent=2, sort_keys=True)

    def format_text(self) -> str:
        lines = [
            "pcc runtime report",
            "==================",
            "Source policy only; no target was built, run, measured or qualified.",
            f"Current source codegen identity: {self.source_codegen_identity}",
            "Environment requests/defaults (not admitted archive configuration):",
        ]
        for name, value in sorted(self.environment.items()):
            lines.append(f"  {name}={value}")
        lines.extend(("", "Common ordinary threaded runtime modules: " + str(len(self.common_runtime_modules)),
                      "Target policies (complete module inventories in JSON):"))
        for target in self.targets:
            lines.append(
                f"  {target.platform} ({target.target}): {len(target.modules)} modules; "
                f"{target.owned_object_format}; waitset={target.waitset_default}; "
                f"cross-module-inline={'enabled' if target.cross_module_inline else 'disabled'}"
            )
            lines.append("    target-specific: " + ", ".join(target.target_specific_modules))
            for optimization in target.optimizations:
                lines.append(
                    f"    {optimization.name}: available={optimization.available}; "
                    f"default_enabled={optimization.default_enabled}; {optimization.distinction}; "
                    "artifact=unknown; native=not-run; benchmark=not-run"
                )
                lines.append(f"      route: {optimization.scope}")
                if optimization.disabled_or_missing_reason:
                    lines.append(f"      reason: {optimization.disabled_or_missing_reason}")
            for gap in target.optimization_gaps:
                lines.append(f"    gap: {gap}")
            for item in target.source_references:
                lines.append(f"    source: {item}")
            for item in target.test_references:
                lines.append(f"    test reference: {item}")
        if self.archive_evidence is not None:
            evidence = self.archive_evidence
            lines.extend((
                "", "Pinned runtime archive evidence:",
                f"  {evidence['target']}: {evidence['source_status']}; "
                f"integrity={evidence['integrity']}; members={evidence['member_count']}",
                f"  archive SHA-256: {evidence['archive_sha256']}",
                f"  recorded codegen: {evidence['source_codegen_identity']}",
                f"  current-source mismatch: {evidence['current_source_mismatch_reason'] or 'none'}",
                "  No per-optimization emission, native semantics or benchmark qualification inferred.",
            ))
        lines.append("")
        for cap in self.capabilities:
            lines.append(f"[{cap.status}] {cap.name}: {cap.summary}")
            for item in cap.evidence:
                lines.append(f"  reference: {item}")
            for item in cap.missing:
                lines.append(f"  missing: {item}")
            lines.append("")
        return "\n".join(lines).rstrip() + "\n"


def _target_policies() -> tuple[tuple[str, ...], tuple[TargetPolicy, ...]]:
    from pcc.frontends.python.owned_runtime_build import (
        cross_module_inline_target,
        is_x86_64_linux_triple,
        runtime_modules,
    )

    runtime_dir = str(Path(__file__).resolve().parents[1] / "runtime")
    # The waitset defaults and object formats describe the existing target
    # source routes; no native code or foreign-host link is executed here.
    specs = (
        (
            "arm64-apple-darwin", "macOS ARM64", "kqueue", "Mach-O64",
            ("pcc/runtime/py/freestanding_darwin_main.py", "pcc/backend/macho_link.py"),
            ("tests/python/test_runtime_cross_module_inline.py",
             "tests/python/test_owned_darwin_time_runtime.py"),
            (),
        ),
        (
            "aarch64-unknown-linux-gnu", "Linux ARM64", "epoll", "ELF64",
            ("pcc/runtime/py/freestanding_linux_aarch64.py",
             "pcc/frontends/python/codegen/unsafe_lowering.py",
             "pcc/backend/owned_elf_link.py"),
            ("tests/python/test_py_io_waitset.py",
             "tests/python/test_aarch64_linux_reference_link_input.py"),
            (),
        ),
        (
            "x86_64-unknown-linux-gnu", "Linux x64", "epoll", "ELF64",
            ("pcc/backend/self_backend_x86_64_linux.py",
             "pcc/backend/owned_elf_link.py"),
            ("tests/python/test_x86_typed_mir.py", "tests/python/test_py_io_waitset.py"),
            ("Typed MIR allocation is host-compiler-only and opt-in (default off). "
             "Native pcc1 may consume a qualified runtime-only compact MIR archive, "
             "but cannot build it or enable the application allocator.",),
        ),
        (
            "x86_64-pc-windows-msvc", "Windows x64", "poll", "PE/COFF",
            ("pcc/runtime/py/freestanding_windows.py", "pcc/backend/pe_x86_64.py"),
            ("tests/python/test_owned_platform_runtime_modules.py",
             "tests/python/test_x86_typed_mir.py"),
            ("The x64 typed MIR allocator is not enabled for the Windows ABI.",),
        ),
    )
    inventories = {
        spec[0]: tuple(runtime_modules(runtime_dir, spec[0], threads=True, gc_stress_every=0))
        for spec in specs
    }
    common = set(inventories[specs[0][0]])
    for modules in inventories.values():
        common.intersection_update(modules)
    # Preserve Makefile/build-owner order rather than reporting a new order.
    common_ordered = tuple(name for name in inventories[specs[0][0]] if name in common)
    targets = []
    for target, platform, waitset, object_format, sources, tests, gaps in specs:
        modules = inventories[target]
        inline = cross_module_inline_target(target)
        if not inline:
            gaps += ("Cross-module runtime inlining is not enabled for this target by the owned builder.",)
        x64_mir = is_x86_64_linux_triple(target)
        optimizations = (
            OptimizationPolicy(
                "runtime.cross-module-inline", inline, inline,
                None if inline else "Owned builder restricts this route to Darwin ARM64.",
                ("pcc/frontends/python/owned_runtime_build.py",),
                "ordinary owned-runtime builder target policy", "parity-gap",
            ),
            OptimizationPolicy(
                "backend.x64-typed-mir", x64_mir, False,
                "Host compiler only; explicit opt-in required." if x64_mir
                else "This allocator supports Linux x64 only.",
                ("pcc/backend/self_backend_x86_64_linux.py",
                 "pcc/frontends/python/owned_runtime_build.py"),
                "host compiler allocation, not application-native pcc1 allocation", "parity-gap",
            ),
            OptimizationPolicy(
                "runtime.x64-compact-mir-archive", x64_mir, False,
                "Explicit opt-in and source-matched archive admission required; native build unavailable."
                if x64_mir else "Runtime-only compact MIR requires Linux x64.",
                ("pcc/frontends/python/owned_runtime_build.py",),
                "host archive construction or native consumption of admitted prebuilt runtime", "parity-gap",
            ),
        )
        arm = target.startswith(("arm64-", "aarch64-"))
        linux = "linux" in target
        darwin = "darwin" in target
        windows = "windows" in target
        shared_runtime = (
            ("runtime.allocator", ("freestanding_allocator",),
             "shared allocator source and module inventory"),
            ("runtime.collector", ("freestanding_gc_backend0_collector", "freestanding_gc_public_collection"),
             "one nonmoving RC plus tracing/cycle collector"),
            ("runtime.atomic-refcount", ("py_obj", "freestanding_thread_kernel_pthread"),
             "atomic threaded owned archive default"),
            ("runtime.containers", ("py_list", "py_dict", "py_set", "py_tuple"),
             "shared managed container owners; no claim of identical generated code or cost"),
            ("runtime.memory-routines", ("freestanding_mem_str",),
             "shared owned memcpy/memmove/memset word-chunk and tail implementation"),
        )
        for name, owners, scope in shared_runtime:
            present = all(owner in modules for owner in owners)
            optimizations += (OptimizationPolicy(
                name, present, present,
                None if present else "Expected owner absent from this target inventory.",
                tuple("pcc/runtime/py/" + owner + ".py" for owner in owners), scope,
            ),)
        if arm:
            register_scope = ("AAPCS64 scalar register projection; default x1-x8 plus "
                              "callee-saved x19-x28, spill slots retained")
            register_sources = ("pcc/backend/self_backend_aarch64_darwin_regalloc.py",
                                "pcc/backend/self_backend_aarch64_darwin.py")
            memory_scope = ("Eligible aligned block SIMD copy/zero; bounded small zero-fill "
                            "chunks; remaining cases call owned/platform memory routines")
            memory_sources = ("pcc/backend/self_backend_aarch64_darwin_calls.py",)
        else:
            register_scope = ("Default finished-text scalar frame-slot promotion; "
                              + ("Win64 rbx/rsi/rdi/r12-r15" if windows else "SysV rbx/r12-r15")
                              + "; typed MIR reported separately")
            register_sources = ("pcc/backend/x86_64_frame_registers.py",
                                "pcc/backend/self_backend_x86_64_linux.py")
            memory_scope = ("Shared x64 intrinsic path emits byte loops for dynamic fills/copies; "
                            "separate constant helpers emit word chunks; owned memory routines are shared")
            memory_sources = ("pcc/backend/self_backend_x86_intrinsics.py",
                              "pcc/backend/self_backend_x86_64_linux.py")
        clock_scope = ("raw Linux syscall (target syscall-number adapter for ARM64)"
                       if linux else "Darwin libSystem clock_gettime (uptime raw for monotonic)"
                       if darwin else "Windows clock_gettime provider via platform dispatch")
        sampler_available = "freestanding_linux_worker_sampler" in modules
        optimizations += (
            OptimizationPolicy("backend.register-allocation", True, True, None,
                               register_sources, register_scope, "platform-implementation"),
            OptimizationPolicy("backend.memory-intrinsics", True, True, None,
                               memory_sources, memory_scope, "parity-gap"),
            OptimizationPolicy("runtime.clock", True, True, None,
                               ("pcc/frontends/python/codegen/unsafe_lowering.py",
                                "pcc/runtime/py/freestanding_platform_time.py")
                               + (("pcc/runtime/py/freestanding_windows.py",) if windows else ()),
                               clock_scope, "platform-implementation"),
            OptimizationPolicy("runtime.io-waitset", True, True, None,
                               ("pcc/runtime/py/freestanding_io_waitset.py",),
                               "Default readiness implementation: " + waitset, "platform-implementation"),
            OptimizationPolicy("runtime.io-waitset-kernel-layout-adapter", linux and arm, linux and arm,
                               None if linux and arm else "Linux ARM64-specific kernel layout; not applicable.",
                               ("pcc/runtime/py/freestanding_linux_aarch64.py",),
                               "ARM64 epoll allocates 16-byte kernel rows, repacks each to 12-byte shared rows, then frees storage.",
                               "platform-implementation"),
            OptimizationPolicy("runtime.cpu-pc-sampler", sampler_available, False,
                               "Explicit opt-in, guarded singleton worker; no automatic startup." if sampler_available
                               else "Owned provider explicitly refuses; no native PC sample transport on this target.",
                               ("pcc/runtime/py/freestanding_linux_worker_sampler.py",
                                "pcc/runtime/py/freestanding_worker_cpu_sampler_unavailable.py"),
                               "Owned runtime worker sampler, not external host profiling tools", "parity-gap"),
        )
        targets.append(TargetPolicy(
            target=target, platform=platform, modules=modules,
            target_specific_modules=tuple(name for name in modules if name not in common),
            cross_module_inline=inline, waitset_default=waitset,
            owned_object_format=object_format,
            source_references=("pcc/runtime/Makefile",
                               "pcc/frontends/python/owned_runtime_build.py",
                               "pcc/runtime/py/freestanding_io_waitset.py") + sources,
            test_references=("tests/python/test_owned_runtime_selection.py",
                             "tests/python/test_freestanding_io_waitset.py",
                             ".github/workflows/pcc1-package-parity.yml") + tests,
            optimizations=optimizations,
            optimization_gaps=gaps,
        ))
    return common_ordered, tuple(targets)



_ARCHIVE_EVIDENCE_SCHEMA = "pcc.diagnostics.runtime_archive_evidence.v1"
_ORDINARY_ARCHIVE_CONFIG = {"refcount": "atomic", "threads": True}


def _pinned_bytes(path: Path, expected: str) -> bytes:
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"runtime evidence SHA-256 mismatch: {path.name}")
    return data


def _archive_source_identity(root: Path) -> str:
    """Compute the existing codegen identity formula at an explicit root.

    Do not import or execute the alternate source tree, change the ambient
    source selector, or relabel a historical archive as current.
    """
    from pcc.driver.bootstrap_cache_identity import runtime_compiler_source_sha256
    from pcc.tools.runtime_archive_provenance import _runtime_emitter_source_identity

    if not (root / "pcc/__init__.py").is_file() or not (root / "scripts/bootstrap.py").is_file():
        raise ValueError("runtime evidence compiler source tree is incomplete")
    return hashlib.sha256(
        (runtime_compiler_source_sha256(root) + ":" + _runtime_emitter_source_identity(root)).encode("ascii")
    ).hexdigest()


def _read_archive_evidence(
    evidence_path: Path, root: Path, current_identity: str, targets: tuple[TargetPolicy, ...],
) -> dict[str, Any]:
    """Verify only an explicitly pinned ordinary runtime archive triplet.

    Archive integrity is not proof of past execution or optimization. Pins
    come from the caller's official receipt, not from self-reported PASS labels.
    """
    from pcc.frontends.python.owned_runtime_build import runtime_modules
    from pcc.tools.runtime_archive_provenance import (
        _is_sha256, manifest_path_for_archive, capi_inventory_path_for_archive,
        verify_runtime_archive_manifest,
    )

    evidence_bytes = evidence_path.read_bytes()
    requested = json.loads(evidence_bytes)
    fields = {
        "schema", "target", "archive", "source_root", "source_codegen_identity",
        "archive_sha256", "manifest_sha256", "capi_sha256",
    }
    if not isinstance(requested, dict) or set(requested) != fields:
        raise ValueError("invalid runtime archive evidence fields")
    if requested["schema"] != _ARCHIVE_EVIDENCE_SCHEMA:
        raise ValueError("invalid runtime archive evidence schema")
    for key in ("source_codegen_identity", "archive_sha256", "manifest_sha256", "capi_sha256"):
        if not _is_sha256(requested[key]):
            raise ValueError(f"invalid runtime archive evidence SHA-256: {key}")
    for key in ("target", "archive", "source_root"):
        if not isinstance(requested[key], str) or not requested[key].strip():
            raise ValueError(f"invalid runtime archive evidence field: {key}")
    target = next((row for row in targets if row.target == requested["target"]), None)
    if target is None:
        raise ValueError("unsupported runtime evidence target")
    source_root = (evidence_path.parent / requested["source_root"]).resolve()
    archive = (evidence_path.parent / requested["archive"]).resolve()
    runtime_root = source_root / "pcc/runtime"
    archive_identity = _archive_source_identity(source_root)
    if archive_identity != requested["source_codegen_identity"]:
        raise ValueError("runtime evidence source codegen identity differs")
    # The parser implements the current inventory contract. If the historical
    # inventory selector is different, decline rather than simulate old code.
    selector = "pcc/frontends/python/owned_runtime_build.py"
    if (source_root / selector).read_bytes() != (root / selector).read_bytes():
        raise ValueError("runtime evidence archive inventory selector differs")
    manifest_path = manifest_path_for_archive(archive)
    capi_path = capi_inventory_path_for_archive(archive)
    manifest_bytes = _pinned_bytes(manifest_path, requested["manifest_sha256"])
    _pinned_bytes(capi_path, requested["capi_sha256"])
    receipt = verify_runtime_archive_manifest(
        archive, runtime_root=runtime_root, manifest_path=manifest_path,
        capi_inventory_path=capi_path, expected_archive_sha256=requested["archive_sha256"],
    )
    # Compare the returned structured manifest to the pinned bytes as well as
    # rechecking sidecar bytes; do not label unrelated receipt contents.
    if receipt != json.loads(manifest_bytes):
        raise ValueError("runtime evidence manifest changed during verification")
    _pinned_bytes(manifest_path, requested["manifest_sha256"])
    _pinned_bytes(capi_path, requested["capi_sha256"])
    if receipt["target_triple"] != target.target:
        raise ValueError("runtime evidence target differs from archive")
    expected = runtime_modules(str(runtime_root), target.target, threads=True, gc_stress_every=0)
    records = receipt["members"]
    if [row["member"] for row in records] != [name + ".o" for name in expected]:
        raise ValueError("runtime evidence ordered member inventory differs")
    for name, row in zip(expected, records, strict=True):
        if row["source"] != "pcc/runtime/py/" + name + ".py":
            raise ValueError("runtime evidence member source identity differs")
        if row.get("runtime_build_config") != _ORDINARY_ARCHIVE_CONFIG:
            raise ValueError("runtime evidence supports only the ordinary atomic threaded archive")
        if row.get("codegen_checksum") != archive_identity:
            raise ValueError("runtime evidence member codegen identity differs")
        if row.get("object_emitter") != "pcc-self-backend-object-writer":
            raise ValueError("runtime evidence member is not owned emitter output")
    # Runtime source members are deliberately excluded from codegen_checksum;
    # bind their actual byte hashes independently before calling this current.
    same_runtime = list(target.modules) == expected
    if same_runtime:
        for row in records:
            path = root / row["source"]
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != row["source_sha256"]:
                same_runtime = False
                break
    current = current_identity == archive_identity and same_runtime
    source_status = "current-source" if current else "historical-source"
    mismatch = None
    if not _is_sha256(current_identity):
        source_status = "current-identity-unknown"
        mismatch = "current source codegen identity unavailable"
    elif current_identity != archive_identity:
        mismatch = "current source codegen identity differs"
    elif not same_runtime:
        mismatch = "current runtime source bytes or ordered inventory differ"
    return {
        "schema": _ARCHIVE_EVIDENCE_SCHEMA,
        "evidence_sha256": hashlib.sha256(evidence_bytes).hexdigest(),
        "target": target.target,
        "source_status": source_status,
        "current_source_mismatch_reason": mismatch,
        "source_codegen_identity": archive_identity,
        "archive_sha256": requested["archive_sha256"],
        "manifest_sha256": requested["manifest_sha256"],
        "capi_sha256": requested["capi_sha256"],
        "integrity": "verified-pinned-archive",
        "runtime_build_config": dict(_ORDINARY_ARCHIVE_CONFIG),
        "member_count": len(records),
        "member_inventory_sha256": receipt["members_sha256"],
        "native_correctness": "not-run",
        "benchmark_measured": "not-run",
    }


def build_runtime_report(evidence_path: Path | None = None) -> RuntimeReport:
    env = {
        "PCC_WITH_THREADS": os.environ.get("PCC_WITH_THREADS", "1"),
        "PCC_REFCOUNT_KIND": os.environ.get("PCC_REFCOUNT_KIND", "atomic"),
    }
    from pcc.tools.runtime_archive_provenance import _codegen_source_root, codegen_checksum

    # Do not label the module inventory with another configured source tree.
    root = Path(__file__).resolve().parents[2]
    try:
        identity = codegen_checksum() if str(_codegen_source_root()) == str(root) else "unknown"
    except (OSError, ValueError):
        identity = "unknown"
    common, targets = _target_policies()
    capabilities = (
        Capability(
            name="gc.single.refcount-tracing",
            status="source-policy",
            summary="one nonmoving collector with reference counting and tracing/cycle collection; historical GC0–4 names are not selectable modes",
            evidence=(
                "pcc/runtime/py/freestanding_gc_public_collection.py",
                "pcc/runtime/py/freestanding_gc_backend0_collector.py",
                "pcc/runtime/py/freestanding_gc_root_operations.py",
                "tests/python/test_gc_cycle_weakref_sync_native.py",
                "tests/python/test_gc_acyclic_singleton_production_native.py",
            ),
        ),
        Capability(
            name="refcount.atomic",
            status="source-policy",
            summary="threaded runtime uses atomic reference counting; atomic is the owned archive builder default",
            evidence=(
                "pcc/runtime/Makefile",
                "pcc/frontends/python/owned_runtime_build.py",
                "pcc/runtime/py/freestanding_thread_kernel_pthread.py",
                "tests/python/test_gc_refcount_strategies.py",
            ),
        ),
        Capability(
            name="threading.native",
            status="partial",
            summary="native threaded kernel is mandatory; threading APIs are source-supported with focused test references, not blanket platform qualification",
            evidence=(
                "pcc/frontends/python/thread_runtime_config.py",
                "pcc/runtime/py/freestanding_thread_kernel_pthread.py",
                "pcc/runtime/py/py_threading.py",
                "tests/python/test_threading_module_native.py",
                "tests/python/test_threading_local.py",
                "tests/python/test_threading_condition_stw.py",
            ),
            missing=("complete same-source execution qualification on every target",),
        ),
        Capability(
            name="io.waitset",
            status="source-policy",
            summary="Darwin kqueue; Linux x64 and ARM64 epoll; Windows poll fallback. ARM64 epoll uses an explicit kernel-layout adapter.",
            evidence=(
                "pcc/runtime/py/freestanding_io_waitset.py",
                "pcc/runtime/py/freestanding_linux_aarch64.py",
                "tests/python/test_py_io_waitset.py",
            ),
        ),
        Capability(
            name="no-libpython",
            status="source-gated",
            summary="owned runtime construction and native linking have source-matched archive and no-libpython gates",
            evidence=(
                "pcc/frontends/python/owned_runtime_build.py",
                "pcc/tools/runtime_archive_provenance.py",
                "scripts/verify_nolibpython.py",
                "tests/python/test_owned_runtime_selection.py",
                ".github/workflows/pcc1-package-parity.yml",
            ),
        ),
    )
    return RuntimeReport(capabilities=capabilities, environment=env,
                         source_codegen_identity=identity,
                         common_runtime_modules=common, targets=targets,
                         archive_evidence=(_read_archive_evidence(Path(evidence_path), root, identity, targets)
                                           if evidence_path is not None else None))


def format_runtime_report(fmt: str = "text", *, evidence_path: Path | None = None) -> str:
    normalized = fmt.strip().lower()
    report = build_runtime_report(evidence_path=evidence_path)
    if normalized == "text":
        return report.format_text()
    if normalized == "json":
        return report.format_json()
    raise ValueError(f"unknown runtime report format {fmt!r}")

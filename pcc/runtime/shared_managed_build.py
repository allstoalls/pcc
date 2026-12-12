"""Explicit compile/link selection for the experimental shared managed ABI.

No Python/default frontend imports this module. Frontend opt-in callers append
its returned object to their link inputs alongside the ordinary *same* owned
runtime archive. It is not a second allocator, collector, or language runtime.
"""


def managed_runtime_objects(runtime_dir, output_dir, target, *, enabled=False):
    """Return optional owned objects; disabled selection has no build side effects.

    Only the first native qualification target is admitted. New lanes must
    preserve envelope extent and run real collection/root/reclaim tests.
    The explicit boolean (not an ambient environment variable) is default off.
    """
    if not enabled:
        return []
    if target != "x86_64-unknown-linux-gnu":
        raise ValueError("experimental shared managed runtime supports Linux x86-64 only")
    import os
    from pcc.frontends.python.owned_runtime_build import (
        _build_runtime_module,
        runtime_build_config,
        runtime_ir_passes,
    )
    from pcc.driver.native_provisioning import require_native_provisioning_allowed

    require_native_provisioning_allowed()
    os.makedirs(output_dir, exist_ok=True)
    name = "py_shared_managed"
    config = dict(runtime_build_config())
    _build_runtime_module(runtime_dir, name, target, output_dir,
                          runtime_ir_passes(runtime_dir), config)
    return [os.path.join(output_dir, name + ".o")]


def admit_managed_runtime_artifacts(runtime_dir, archive_path, object_path, target):
    """Admit the explicit same-source ordinary archive and shared companion.

    Return the exact companion bytes to stage privately; the caller binds the
    archive's verified digest to its owned link. No provisioning or fallback.
    """
    if target != "x86_64-unknown-linux-gnu":
        raise ValueError("managed runtime supports Linux x86-64 only")
    from pathlib import Path
    import json
    from pcc.backend.owned_elf_inputs import file_sha256
    from pcc.frontends.python.owned_runtime_build import runtime_build_config, _manifest_matches_config
    from pcc.tools.runtime_archive_provenance import (
        codegen_checksum, verify_runtime_archive_manifest,
        manifest_is_stale_for_current_codegen, _validate_member_record,
    )
    archive, companion = Path(archive_path), Path(object_path)
    receipt = Path(str(companion) + ".provenance.json")
    if (archive.name != "libpy_runtime_pcc_py.a" or companion.name != "py_shared_managed.o"
            or any(not p.is_file() or p.is_symlink() for p in (archive, companion, receipt))):
        raise ValueError("managed Go requires the explicit regular owned archive and companion receipt")
    archive = archive.resolve(strict=True)
    companion = companion.resolve(strict=True)
    receipt = Path(str(companion) + ".provenance.json")
    root = Path(runtime_dir).resolve(strict=True)
    config = runtime_build_config()
    identity = codegen_checksum()
    digest = file_sha256(str(archive))
    manifest = verify_runtime_archive_manifest(
        archive, runtime_root=root, expected_archive_sha256=digest)
    if (identity == "unknown" or manifest_is_stale_for_current_codegen(manifest)
            or not _manifest_matches_config(manifest, str(root), target, config)):
        raise ValueError("managed Go ordinary runtime source, codegen, target or config differs")
    if companion.stat().st_size <= 0 or companion.stat().st_size > 16 * 1024 * 1024:
        raise ValueError("managed companion size differs from admitted range")
    if receipt.stat().st_size <= 0 or receipt.stat().st_size > 1024 * 1024:
        raise ValueError("managed companion provenance size differs")
    data = companion.read_bytes()
    record = json.loads(receipt.read_text())
    if (not isinstance(record, dict)
            or _validate_member_record(record, member=companion.name,
                member_bytes=data, runtime_root=root) != target
            or record.get("source") != "pcc/runtime/py/py_shared_managed.py"
            or record.get("codegen_checksum") != identity
            or record.get("runtime_build_config") != config
            or record.get("object_emitter") != "pcc-self-backend-object-writer"
            or record.get("uses_host_cc") is not False):
        raise ValueError("managed companion source, codegen, target, config or emitter differs")
    return str(archive), digest, data

"""Self-backend native-link orchestration behind the pipeline facade."""

from __future__ import annotations

import os
import json
import subprocess
import sys
import tempfile
import time
import traceback

from pcc.frontends.python.pipeline_modes import failed_process_detail
from pcc.frontends.python.pipeline_native_link import runtime_archive_link_args_for_owner
from typing import Optional


class SelfBackendLinkError(RuntimeError):
    """The selected self-backend link contract could not be completed."""


_failed_process_detail = failed_process_detail


def native_extension_exports_supported(target_triple: str) -> bool:
    """Whether a program for the target can import C extension modules.

    The owned linker publishes the C API in the program, and the program's
    loader opens a shared library that uses it.
    """
    from pcc.backend.self_backend_target_match import (
        is_aarch64_darwin_triple, is_aarch64_linux_triple, is_x86_64_linux_triple,
    )

    return (is_aarch64_darwin_triple(target_triple)
            or is_aarch64_linux_triple(target_triple)
            or is_x86_64_linux_triple(target_triple))


def validate_object_inputs(object_inputs, *, out_path, target_triple):
    """Admit explicit external relocatables by content, never linker flags."""
    return tuple(path for path, _ in validated_objects(
        object_inputs, out_path=out_path, target_triple=target_triple,
    ))


def validated_objects(object_inputs, *, out_path, target_triple):
    """Give the linker the very bytes admitted for each input, in argument order."""
    from pcc.backend.self_backend_target_match import (
        is_aarch64_apple_triple, is_aarch64_linux_triple,
        is_x86_64_linux_triple, is_x86_64_windows_triple,
    )

    if isinstance(object_inputs, (str, bytes)):
        raise SelfBackendLinkError("object_inputs must be a sequence of object paths")
    if not (is_aarch64_apple_triple(target_triple)
            or is_aarch64_linux_triple(target_triple)
            or is_x86_64_linux_triple(target_triple)
            or is_x86_64_windows_triple(target_triple)):
        raise SelfBackendLinkError("unsupported object-input target: " + target_triple)
    protected = tuple(str(out_path) + suffix for suffix in (
        "", ".tmp", ".owned.tmp", ".pcc-link.tmp", ".tmp.pcc-link.tmp",
    ))
    for index, value in enumerate(object_inputs):
        try:
            path = os.fspath(value)
            if (not isinstance(path, str) or path.startswith(("-", "@"))
                    or not path.lower().endswith((".o", ".obj"))):
                raise ValueError("expected an explicit .o or .obj path")
            if not os.path.isfile(path):
                raise ValueError("object input is not a regular file")
            canonical = os.path.normcase(os.path.realpath(path))
            if any(canonical == os.path.normcase(os.path.realpath(output)) for output in protected):
                raise ValueError("link output aliases object input")
            for output in protected:
                if os.path.exists(output):
                    # Native os.path does not yet expose file identity. Refuse
                    # existing outputs when hardlink identity cannot be checked.
                    samefile = getattr(os.path, "samefile", None)
                    if samefile is None:
                        raise ValueError("cannot verify existing output file identity")
                    if samefile(path, output):
                        raise ValueError("link output aliases object input")
            with open(path, "rb") as stream:
                data = stream.read()
            if is_x86_64_windows_triple(target_triple):
                from pcc.backend.coff_x86_64 import parse_object as parse_coff
                parse_coff(data)
                # IMAGE_FILE_EXECUTABLE_IMAGE / IMAGE_FILE_DLL are images,
                # even if their other COFF fields resemble a relocatable.
                if data[18] & 0x02 or data[19] & 0x20:
                    raise ValueError("COFF image is not a relocatable object")
            elif is_aarch64_linux_triple(target_triple) or is_x86_64_linux_triple(target_triple):
                from pcc.backend.elf_x86_64 import parse_relocatable
                obj = parse_relocatable(data)
                machine = 183 if is_aarch64_linux_triple(target_triple) else 62
                if obj.machine != machine:
                    raise ValueError("object machine differs from selected ELF target")
            else:
                from pcc.backend import macho_spec
                from pcc.backend.macho_link import _check_input_platform
                obj = macho_spec.parse_object(data)
                if (obj.header["filetype"] != macho_spec.MH_OBJECT
                        or obj.header["cputype"] != macho_spec.CPU_TYPE_ARM64
                        or obj.header["cpusubtype"] != macho_spec.CPU_SUBTYPE_ARM64_ALL):
                    raise ValueError("object input is not an arm64-all MH_OBJECT")
                _check_input_platform(obj, index, target_triple)
        except Exception as exc:
            raise SelfBackendLinkError(
                "invalid object input " + repr(value) + " for " + target_triple
                + ": " + str(exc)
            ) from exc
        yield path, data


def link_paths(
    ll_paths,
    out_path: str,
    runtime_archive: Optional[str],
    verbose: bool,
    *,
    needs_native_extension_exports: bool = False,
    extra_link_inputs: tuple[str, ...] = (),
    extra_link_args: tuple[str, ...] = (),
    profile: Optional[dict] = None,
    normalize_ir,
    link_ir_texts,
    profile_begin,
    profile_end,
) -> None:
    """Read LLVM modules and delegate the native self-backend link."""
    normalized_paths: list[str] = []
    for path in ll_paths:
        normalized_paths.append(str(path))
    normalized_out = str(out_path)
    normalized_runtime = (
        None if runtime_archive is None else str(runtime_archive)
    )

    with tempfile.TemporaryDirectory(prefix="pcc_py_self_") as tmp:
        ir_texts: list[str] = []
        started = profile_begin(profile)
        for ll_path in normalized_paths:
            with open(ll_path, "r", encoding="utf-8") as stream:
                ir_texts.append(normalize_ir(stream.read()))
        profile_end(profile, "link_self_read_ll", started)
        link_ir_texts(
            ir_texts,
            normalized_out,
            normalized_runtime,
            verbose,
            needs_native_extension_exports=needs_native_extension_exports,
            extra_link_inputs=extra_link_inputs,
            extra_link_args=extra_link_args,
            tmp_dir=tmp,
            profile=profile,
        )


_FUNCTION_MAP_FOR = "PCC_OWNED_ELF_FUNCTION_MAP_FOR"
_FUNCTION_MAP_SUFFIX = ".functions.jsonl"


def _function_map_request(requested: str) -> str:
    # This is a diagnostic for one exact final owned artifact, not every
    # executable created by descendants of a compiler invocation.
    if not os.path.isabs(requested) or os.path.abspath(requested) != requested:
        raise SelfBackendLinkError("function map requires an exact absolute output path")
    return requested


def _function_map_host_is_x64_linux() -> bool:
    from pcc.backend.self_backend_target_match import is_x86_64_linux_triple
    from pcc.frontends.python.pipeline_targets import host_target_triple
    return sys.platform == "linux" and is_x86_64_linux_triple(host_target_triple())


def _function_map_stage_header(path: str, image_path: str):
    from pcc.backend.self_backend_target_match import is_x86_64_linux_triple
    if (not os.path.isfile(path) or os.path.islink(path)
            or not os.path.isfile(image_path) or os.path.islink(image_path)):
        raise SelfBackendLinkError("function map requires regular staged files")
    try:
        with open(path, "r", encoding="utf-8") as stream:
            first = stream.readline()
            header = json.loads(first)
            if (not first.endswith("\n") or type(header) is not dict
                    or header.get("schema") != "pcc.owned-elf-function-map.v1"
                    or type(header.get("target")) is not str
                    or not is_x86_64_linux_triple(header["target"])
                    or type(header.get("image_bytes")) is not int or header["image_bytes"] <= 0
                    or type(header.get("image_sha256")) is not str
                    or len(header["image_sha256"]) != 64
                    or type(header.get("function_count")) is not int or header["function_count"] < 0):
                raise SelfBackendLinkError("function map has an invalid staged header")
            count = 0
            while True:
                row = stream.readline()
                if not row:
                    break
                if not row.endswith("\n") or not row.strip():
                    raise SelfBackendLinkError("function map has an incomplete staged row")
                count += 1
                if count > header["function_count"]:
                    raise SelfBackendLinkError("function map row count differs")
            if count != header["function_count"]:
                raise SelfBackendLinkError("function map row count differs")
    except (ValueError, TypeError, OSError) as exc:
        raise SelfBackendLinkError("function map staged header could not be read") from exc
    _verify_function_map_image(header, image_path)
    return header


def _verify_function_map_image(header, image_path: str) -> None:
    from pcc.backend.owned_elf_inputs import file_sha256
    if (not os.path.isfile(image_path) or os.path.islink(image_path)
            or os.path.getsize(image_path) != header["image_bytes"]
            or file_sha256(image_path) != header["image_sha256"]):
        raise SelfBackendLinkError("function map image SHA/size differs")


def finish_executable(
    tmp_out_path: str,
    out_path: str,
    profile,
    *,
    signature_owned_by_pcc: bool = False,
    profile_begin,
    profile_end,
    publish_sync_enabled,
) -> None:
    """Publish an executable without replacing a pcc-owned signature."""
    requested_function_map = os.environ.get(_FUNCTION_MAP_FOR, "")
    function_map_stage = ""
    if requested_function_map and os.path.abspath(str(out_path)) == _function_map_request(requested_function_map):
        if (not signature_owned_by_pcc or not _function_map_host_is_x64_linux()
                or os.path.abspath(str(tmp_out_path)) != requested_function_map + ".tmp"):
            raise SelfBackendLinkError("function map requires the exact owned x86-64 Linux final publication")
        function_map_stage = requested_function_map + ".tmp" + _FUNCTION_MAP_SUFFIX
        function_map_final = requested_function_map + _FUNCTION_MAP_SUFFIX
        if os.path.lexists(function_map_final):
            raise SelfBackendLinkError("function map requires a fresh final sidecar")
        function_map_header = _function_map_stage_header(function_map_stage, str(tmp_out_path))
    if sys.platform == "darwin" and not signature_owned_by_pcc:
        started = profile_begin(profile)
        subprocess.run(
            ["/usr/bin/codesign", "--force", "-s", "-", tmp_out_path],
            check=True,
        )
        subprocess.run(
            ["/usr/bin/codesign", "--verify", tmp_out_path],
            check=True,
        )
        profile_end(profile, "link_self_codesign", started)

    started = profile_begin(profile)
    os.replace(tmp_out_path, out_path)
    profile_end(profile, "link_self_publish_move", started)
    if function_map_stage:
        # Only publish the final sidecar after the ordinary final image move
        # and profile completion. Recheck the *actual* final bytes, not merely
        # the old temporary path; a failed second move leaves no valid map.
        _verify_function_map_image(function_map_header, str(out_path))
        if os.path.lexists(function_map_final):
            raise SelfBackendLinkError("function map final sidecar appeared during publication")
        os.replace(function_map_stage, function_map_final)
    if sys.platform != "darwin":
        return

    if not signature_owned_by_pcc:
        started = profile_begin(profile)
        subprocess.run(["/usr/bin/codesign", "--verify", out_path], check=True)
        profile_end(profile, "link_self_codesign", started)
    started = profile_begin(profile)
    with open(out_path, "rb") as stream:
        if publish_sync_enabled():
            os.fsync(stream.fileno())
        else:
            while stream.read(1024 * 1024):
                pass
    profile_end(profile, "link_self_publish_barrier", started)


def _owned_macho_link_covers_surface(
    *,
    asm_path,
    pcc_asm_inputs,
    pcc_native_object_inputs,
    pcc_internal_input_manifest,
    semantic_layout_policy,
    link_profile_path,
) -> bool:
    """True when the in-process owned Mach-O link covers this request.

    The owned in-process entry assembles one or more internal inputs, adds
    caller object inputs and one runtime archive, and links an executable.
    Ordered input manifests and profiles use this same owner. Semantic layout
    remains a separate migration boundary.
    """
    if semantic_layout_policy:
        return False
    if pcc_internal_input_manifest:
        return True
    if pcc_asm_inputs and pcc_native_object_inputs:
        return False
    if not asm_path and not pcc_asm_inputs and not pcc_native_object_inputs:
        return False
    return True


def _write_executable(path, pieces) -> None:
    temporary = str(path) + ".owned.tmp"
    with open(temporary, "wb") as stream:
        for piece in pieces:
            stream.write(piece)
    os.chmod(temporary, 0o755)
    os.replace(temporary, str(path))


def _write_link_profile(path: str, phases, total_ms: float, asm_count: int, native_count: int,
                        object_count: int, archive_count: int) -> None:
    payload = {
        "schema": "pcc.macho-link-profile.v1",
        "phases_ms": phases,
        "total_ms": total_ms,
        "inputs": {
            "asm": asm_count,
            "native_object": native_count,
            "object": object_count,
            "archive": archive_count,
        },
    }
    with open(path, "w", encoding="utf-8") as stream:
        stream.write(json.dumps(payload, sort_keys=True) + "\n")


def _owned_macho_link_in_process(
    *,
    asm_path,
    pcc_asm_inputs,
    pcc_native_object_inputs,
    runtime_archive,
    extra_link_inputs,
    tmp_out_path,
    link_profile_path=None,
    pcc_internal_input_manifest=None,
    coordinator_timing=None,
    export_symbols=(),
) -> None:
    """Link with pcc's owned Mach-O toolchain in this process.

    The Mach-O implementation is imported here rather than at module import so
    a stage that never links pcc-owned output does not pull it in. Removing
    the host-Python link seam is the point: an installed native pcc1 has no
    interpreter to run ``scripts/pcc_link_macho.py``.
    """
    from pcc.backend.macho_exec import prepare_executable_object, link_prepared_executable
    from pcc.backend.macho_codesign import parse_signature, _build_signature_prefix
    from pcc.backend.macho_internal_inputs import load_ordered_link_inputs, read_internal_input_manifest
    import gc

    pending = []
    link_failure = None
    # Link records are acyclic and die by reference count. Automatic
    # collections only re-traversed a growing heap: a seventh of a native link.
    collector_was_enabled = gc.isenabled()
    gc.disable()
    try:
        compact_budget = None
        import sys as execution_runtime
        if execution_runtime.implementation.name == "cpython":
            phase_events = None
            if os.environ.get("PCC_MACHO_LINK_PHASE_EVENTS", "") == "1":
                try:
                    from pcc.backend.macho_host_phase import phase_callback_from_environment
                    phase_events = phase_callback_from_environment()
                    if phase_events is not None:
                        phase_events("link_begin")
                except BaseException:
                    phase_events = None
            from pcc.backend.stackmap_host_budget import (
                host_compact_stackmap_budget,
            )
            compact_budget = host_compact_stackmap_budget()
            if phase_events is not None:
                phase_events("host_budget_available" if compact_budget is not None else "host_budget_unavailable")
        started = time.monotonic()
        phases = {"assemble_pool": 0.0, "decode_pco": 0.0, "prepare_link": 0.0,
                  "sign": 0.0, "validate": 0.0, "write": 0.0}
        stage_started = 0
        if coordinator_timing is not None:
            stage_started = coordinator_timing.begin("macho_stage_inputs")
        objects = []
        if pcc_internal_input_manifest:
            if asm_path or pcc_asm_inputs or pcc_native_object_inputs:
                raise SelfBackendLinkError("ordered internal-input manifest cannot be combined with direct internal inputs")
            ordered = read_internal_input_manifest(pcc_internal_input_manifest)
        else:
            ordered = [("ASM", asm_path)] if asm_path else []
            ordered.extend(("ASM", path) for path in pcc_asm_inputs)
            ordered.extend(("PCO", path) for path in pcc_native_object_inputs)
        asm_count = 0
        native_count = 0
        archives = []
        windowed = False
        sign_times = [0.0, 0.0]

        def link_phase(event):
            if event == "sign_begin":
                sign_times[0] = time.monotonic()
            elif event == "sign_end":
                sign_times[1] += (time.monotonic() - sign_times[0]) * 1000.0

        # The library modules' part of a link is the same for every program
        # that imports them, and the runtime's own part for every program that
        # selects the same members, so each is linked once and kept.
        image = None
        keeps_parts = (runtime_archive is not None and not export_symbols and not extra_link_inputs
                       and os.environ.get("PCC_MACHO_LINK_PHASE_EVENTS", "") != "1")
        if keeps_parts:
            from pcc.frontends.python.pipeline_library_link import link_with_library
            before_link = time.monotonic()
            pieces = link_with_library(ordered, str(runtime_archive))
            if pieces is not None:
                if coordinator_timing is not None:
                    coordinator_timing.complete("macho_stage_inputs", stage_started)
                before_write = time.monotonic()
                phases["prepare_link"] = (before_write - before_link) * 1000.0
                _write_executable(tmp_out_path, pieces)
                finished = time.monotonic()
                phases["write"] = (finished - before_write) * 1000.0
                if link_profile_path:
                    asm_count = sum([1 for kind, _path in ordered if kind == "ASM"])
                    _write_link_profile(link_profile_path, phases, (finished - started) * 1000.0,
                                        asm_count, len(ordered) - asm_count, 0, 1)
                return
        if keeps_parts:
            from pcc.frontends.python.pipeline_runtime_prelink import link_with_prelinked_runtime
            before_link = time.monotonic()
            image = link_with_prelinked_runtime(
                ordered, str(runtime_archive),
                phase_callback=link_phase, coordinator_timing=coordinator_timing,
            )
        prelinked = image is not None
        if prelinked:
            if coordinator_timing is not None:
                coordinator_timing.complete("macho_stage_inputs", stage_started)
            for kind, _path in ordered:
                if kind == "ASM":
                    asm_count += 1
                else:
                    native_count += 1
        import sys as execution_runtime
        if execution_runtime.implementation.name == "cpython":
            # Both executable kinds can stream PCO inputs. The staged
            # output writer does not encode an export trie.
            if (not prelinked and compact_budget is not None and ordered
                    and not extra_link_inputs and all(kind == "PCO" for kind, _path in ordered)):
                from pcc.backend.macho_host_prepare import prepare_executable_from_paths
                from pcc.backend.macho_host_output import _owned_output_supported
                staged_rows = not export_symbols and _owned_output_supported()
                if export_symbols:
                    from pcc.backend.macho_exec import _check_compact_export_peak
                    _check_compact_export_peak(compact_budget, export_symbols, 0, "Mach-O export roots")
                compact_budget.check_peak(0, entries=len(ordered), label="Mach-O ordered path projection")
                before_link = time.monotonic()
                if phase_events is not None:
                    phase_events("prepare_inputs_begin")
                prepare_started = 0
                if coordinator_timing is not None:
                    coordinator_timing.complete("macho_stage_inputs", stage_started)
                    prepare_started = coordinator_timing.begin("macho_prepare_inputs")
                pending = [prepare_executable_from_paths(
                    [path for _kind, path in ordered],
                    archive_paths=() if runtime_archive is None else (runtime_archive,),
                    compact_budget=compact_budget,
                    caller_owners=(ordered, pcc_native_object_inputs, pcc_asm_inputs,
                                   pcc_internal_input_manifest, extra_link_inputs),
                    _phase_callback=phase_events,
                    _staged_rows=staged_rows,
                    required_symbols=export_symbols,
                )]
                if coordinator_timing is not None:
                    coordinator_timing.complete("macho_prepare_inputs", prepare_started)
                if phase_events is not None:
                    phase_events("prepare_inputs_end")
                native_count = len(ordered)
                windowed = True
        if not windowed and not prelinked:
            import sys as execution_runtime
            if execution_runtime.implementation.name == "cpython":
                if phase_events is not None:
                    phase_events("reference_prepare_begin")
            # Phase times stay the sum of the inputs' own load times.
            loaded = load_ordered_link_inputs(ordered)
            for position in range(len(loaded)):
                loaded_object, elapsed_ms = loaded[position]
                loaded[position] = None
                objects.append(loaded_object)
                if ordered[position][0] == "ASM":
                    asm_count += 1
                    phases["assemble_pool"] += elapsed_ms
                else:
                    native_count += 1
                    phases["decode_pco"] += elapsed_ms
            loaded = None
            loaded_object = None
            before_extras = time.monotonic()
            for path in extra_link_inputs or ():
                with open(path, "rb") as stream:
                    objects.append(stream.read())
            archives = []
            if runtime_archive is not None:
                with open(runtime_archive, "rb") as stream:
                    archives.append(stream.read())
            before_link = time.monotonic()
            phases["decode_pco"] += (before_link - before_extras) * 1000.0
            prepare_started = 0
            if coordinator_timing is not None:
                coordinator_timing.complete("macho_stage_inputs", stage_started)
                prepare_started = coordinator_timing.begin("macho_prepare_inputs")
            # These inputs are private to this link invocation. Transfer them so
            # the merge can retire decoded graphs before constructing its result.
            if export_symbols:
                if coordinator_timing is None:
                    pending = [prepare_executable_object(
                        objects, archives=archives, _consume_inputs=True, _source_view=True,
                        runtime_main=True,
                        required_symbols=export_symbols, compact_budget=compact_budget,
                    )]
                else:
                    pending = [prepare_executable_object(
                        objects, archives=archives, _consume_inputs=True, _source_view=True,
                        runtime_main=True,
                        required_symbols=export_symbols, compact_budget=compact_budget,
                        coordinator_timing=coordinator_timing,
                    )]
            elif compact_budget is None:
                if coordinator_timing is None:
                    pending = [prepare_executable_object(
                        objects, archives=archives, _consume_inputs=True, _source_view=True,
                        runtime_main=True,
                    )]
                else:
                    pending = [prepare_executable_object(
                        objects, archives=archives, _consume_inputs=True, _source_view=True,
                        runtime_main=True,
                        coordinator_timing=coordinator_timing,
                    )]
            else:
                if coordinator_timing is None:
                    pending = [prepare_executable_object(
                        objects, archives=archives, _consume_inputs=True, _source_view=True,
                        runtime_main=True,
                        compact_budget=compact_budget,
                    )]
                else:
                    pending = [prepare_executable_object(
                        objects, archives=archives, _consume_inputs=True, _source_view=True,
                        runtime_main=True,
                        compact_budget=compact_budget, coordinator_timing=coordinator_timing,
                    )]
            if coordinator_timing is not None:
                coordinator_timing.complete("macho_prepare_inputs", prepare_started)
            import sys as execution_runtime
            if execution_runtime.implementation.name == "cpython":
                if phase_events is not None:
                    phase_events("reference_prepare_end")
        objects.clear()
        archives.clear()
        image_started = 0
        if coordinator_timing is not None:
            image_started = coordinator_timing.begin("macho_link_image")
        owned_output = False
        if windowed:
            import sys as execution_runtime
            if execution_runtime.implementation.name == "cpython":
                from pcc.backend.macho_host_output import (
                    _owned_output_supported,
                    link_owned_executable,
                )
                owned_output = not export_symbols and _owned_output_supported()
                if not owned_output and getattr(pending[0], "_host_row_store", None) is not None:
                    raise SelfBackendLinkError("owned host eligibility changed while staged relocation rows were pending")
                if phase_events is not None:
                    phase_events("owned_output_selected" if owned_output else "reference_output_selected")
                if owned_output:
                    image = link_owned_executable(
                        pending.pop(), entry="_main", phase_callback=link_phase,
                        compact_budget=compact_budget,
                        caller_owners=(ordered, pcc_native_object_inputs, pcc_asm_inputs,
                                       pcc_internal_input_manifest, extra_link_inputs),
                        _phase_callback=phase_events,
                    )
        if not owned_output:
            import sys as execution_runtime
            if execution_runtime.implementation.name == "cpython":
                if phase_events is not None:
                    phase_events("reference_link_begin")
        if export_symbols:
            if coordinator_timing is None:
                image = link_prepared_executable(
                    pending.pop(), entry="_main", phase_callback=link_phase,
                    export_symbols=export_symbols, compact_budget=compact_budget,
                )
            else:
                image = link_prepared_executable(
                    pending.pop(), entry="_main", phase_callback=link_phase,
                    export_symbols=export_symbols, compact_budget=compact_budget,
                    coordinator_timing=coordinator_timing,
                )
        elif not owned_output and not prelinked and compact_budget is None:
            if coordinator_timing is None:
                image = link_prepared_executable(
                    pending.pop(), entry="_main", phase_callback=link_phase,
                )
            else:
                image = link_prepared_executable(
                    pending.pop(), entry="_main", phase_callback=link_phase,
                    coordinator_timing=coordinator_timing,
                )
        elif not owned_output and not prelinked:
            if coordinator_timing is None:
                image = link_prepared_executable(
                    pending.pop(), entry="_main", phase_callback=link_phase,
                    compact_budget=compact_budget,
                )
            else:
                image = link_prepared_executable(
                    pending.pop(), entry="_main", phase_callback=link_phase,
                    compact_budget=compact_budget, coordinator_timing=coordinator_timing,
                )
        if not owned_output:
            import sys as execution_runtime
            if execution_runtime.implementation.name == "cpython":
                if phase_events is not None:
                    phase_events("reference_link_end")
        if coordinator_timing is not None:
            coordinator_timing.complete("macho_link_image", image_started)
        before_validate = time.monotonic()
        verify_started = 0
        if coordinator_timing is not None:
            verify_started = coordinator_timing.begin("macho_verify_signature")
        import sys as execution_runtime
        if execution_runtime.implementation.name == "cpython":
            if phase_events is not None:
                phase_events("signature_verify_begin")
        phases["sign"] = sign_times[1]
        phases["prepare_link"] = (before_validate - before_link) * 1000.0 - sign_times[1]
        signature = parse_signature(image)
        if signature.identifier != b"pcc-linked" or signature.dataoff + signature.datasize != len(image):
            raise SelfBackendLinkError("owned linker produced an invalid signature boundary")
        # CPython can hash this view without a full image slice. Nobody has
        # measured that natively, so the raw-byte estimate allows for a copy.
        if compact_budget is not None:
            if owned_output:
                import sys as execution_runtime
                if execution_runtime.implementation.name == "cpython":
                    from pcc.backend.macho_host_output import check_signature_verification
                    check_signature_verification(
                        image, signature, compact_budget,
                        caller_owners=(ordered, pcc_native_object_inputs, pcc_asm_inputs,
                                       pcc_internal_input_manifest, extra_link_inputs),
                    )
            else:
                compact_budget.check_peak(
                    2 * len(image) + signature.datasize,
                    label="owned Mach-O signature verification snapshot",
                )
        expected_signature = _build_signature_prefix(
            image, signature.dataoff, identifier=signature.identifier,
            exec_seg_base=signature.exec_seg_base, exec_seg_limit=signature.exec_seg_limit,
            exec_seg_flags=signature.exec_seg_flags,
        )
        if image[signature.dataoff:] != expected_signature:
            raise SelfBackendLinkError("owned linker produced stale signature page hashes")
        if coordinator_timing is not None:
            coordinator_timing.complete("macho_verify_signature", verify_started)
        before_write = time.monotonic()
        write_started = 0
        if coordinator_timing is not None:
            write_started = coordinator_timing.begin("macho_write_image")
        import sys as execution_runtime
        if execution_runtime.implementation.name == "cpython":
            if phase_events is not None:
                phase_events("signature_verify_end")
                phase_events("write_begin")
        phases["validate"] = (before_write - before_validate) * 1000.0
        _write_executable(tmp_out_path, [image])
        finished = time.monotonic()
        if coordinator_timing is not None:
            coordinator_timing.complete("macho_write_image", write_started)
        import sys as execution_runtime
        if execution_runtime.implementation.name == "cpython":
            if phase_events is not None:
                phase_events("write_end")
        phases["write"] = (finished - before_write) * 1000.0
        if link_profile_path:
            _write_link_profile(link_profile_path, phases, (finished - started) * 1000.0,
                                asm_count, native_count, len(extra_link_inputs or ()),
                                1 if runtime_archive is not None else 0)
        import sys as execution_runtime
        if execution_runtime.implementation.name == "cpython":
            if phase_events is not None:
                phase_events("link_end")
    except SelfBackendLinkError as exc:
        link_failure = exc
        raise
    except Exception as exc:
        link_failure = exc
        # This link runs in-process, so the traceback -- not a child exit
        # code -- is the diagnosis.  `failed_process_detail` describes a
        # failed *child process*; on this path it reduces a real linker bug
        # to a bare type and message, which is how a stage that rebuilt and
        # failed nine times in a row reported no reason at all.
        raise SelfBackendLinkError(
            "owned in-process link failed: "
            + type(exc).__name__ + ": " + str(exc)
            + "\n"
            + traceback.format_exc()
        ) from exc

    except BaseException as exc:
        link_failure = exc
        raise
    finally:
        import sys as execution_runtime
        if execution_runtime.implementation.name == "cpython":
            from pcc.backend.macho_host_prepare import close_staged_source_rows
            for source in pending:
                close_staged_source_rows(source, _error=link_failure)
        pending.clear()
        link_failure = None
        if collector_was_enabled:
            gc.enable()


def run_link_command(
    cmd,
    asm_path: Optional[str],
    tmp_out_path,
    runtime_archive,
    extra_link_inputs,
    verbose,
    *,
    extra_link_args: tuple[str, ...] = (),
    needs_native_extension_exports: bool = False,
    pcc_asm_inputs: tuple[str, ...] = (),
    pcc_native_object_inputs: tuple[str, ...] = (),
    pcc_internal_input_manifest: Optional[str] = None,
    semantic_layout_policy: Optional[str] = None,
    link_profile_path: Optional[str] = None,
    target_triple: Optional[str] = None,
    coordinator_timing=None,
    verified_capi_export_symbols=None,
    resolve_self_link_mode,
    validate_pcc_self_link_surface,
    repo_root_for_link,
    host_python_command,
    build_pcc_link_command,
    log,
    join_strings,
) -> None:
    """Run exactly the selected linker; never fall back after selection."""
    from pcc.frontends.python.pipeline_targets import host_target_triple
    from pcc.backend.self_backend_target_match import target_os_name
    selected_target = target_triple or host_target_triple()
    selected_mode = resolve_self_link_mode(
        needs_native_extension_exports=needs_native_extension_exports,
        extra_link_args=extra_link_args,
    )
    requested_function_map = os.environ.get(_FUNCTION_MAP_FOR, "")
    function_map_path = ""
    if requested_function_map and os.path.abspath(str(tmp_out_path)) == _function_map_request(requested_function_map) + ".tmp":
        from pcc.backend.self_backend_target_match import is_x86_64_linux_triple
        if (selected_mode != "pcc" or not _function_map_host_is_x64_linux()
                or not is_x86_64_linux_triple(selected_target)):
            raise SelfBackendLinkError("function map requires the owned x86-64 Linux linker")
        function_map_path = requested_function_map + ".tmp" + _FUNCTION_MAP_SUFFIX
        # Native os.path lacks samefile. Fresh private stage names prevent
        # reusing a stale map or following an existing hardlink/symlink into
        # an input; ordinary OFF links keep their existing path contract.
        if any(os.path.lexists(path) for path in (
                requested_function_map + _FUNCTION_MAP_SUFFIX,
                function_map_path, function_map_path + ".pcc-link.tmp",
                requested_function_map + ".tmp", requested_function_map + ".tmp.pcc-link.tmp")):
            raise SelfBackendLinkError("function map requires fresh staged and final sidecar paths")
    if semantic_layout_policy and (
        selected_mode != "pcc" or target_os_name(selected_target) != "darwin"
    ):
        raise SelfBackendLinkError(
            "Mach-O semantic layout requires the pcc-owned Darwin linker"
        )
    if selected_mode != "pcc":
        subprocess.run(cmd, check=True)
        return

    export_symbols = ()
    export_archive_identity = ()
    if needs_native_extension_exports:
        if not native_extension_exports_supported(selected_target):
            raise SelfBackendLinkError(
                "native-extension exports require the owned Darwin arm64 or Linux linker"
            )
        if semantic_layout_policy:
            raise SelfBackendLinkError("native-extension exports do not support semantic layout")
        if not runtime_archive:
            raise SelfBackendLinkError("native-extension exports require a verified runtime archive")
        if verified_capi_export_symbols is None:
            raise SelfBackendLinkError("native-extension exports require a verified C-API inventory reader")
        if target_os_name(selected_target) == "darwin" and not _owned_macho_link_covers_surface(
            asm_path=asm_path,
            pcc_asm_inputs=pcc_asm_inputs,
            pcc_native_object_inputs=pcc_native_object_inputs,
            pcc_internal_input_manifest=pcc_internal_input_manifest,
            semantic_layout_policy=semantic_layout_policy,
            link_profile_path=link_profile_path,
        ):
            raise SelfBackendLinkError("native-extension exports require the in-process owned link surface")

    if needs_native_extension_exports:
        validate_pcc_self_link_surface(
            extra_link_args=extra_link_args,
            needs_native_extension_exports=True,
            target_triple=selected_target,
        )
        if target_os_name(selected_target) == "linux":
            from pcc.backend.owned_elf_inputs import file_sha256
            try:
                export_archive_identity = (str(runtime_archive), file_sha256(str(runtime_archive)))
            except OSError as exc:
                raise SelfBackendLinkError("cannot read runtime archive for verified C-API inventory") from exc
            export_symbols = tuple(verified_capi_export_symbols(
                str(runtime_archive), target_triple=selected_target,
                expected_archive_sha256=export_archive_identity[1],
            ))
        else:
            export_symbols = tuple(verified_capi_export_symbols(str(runtime_archive)))
        if not export_symbols:
            raise SelfBackendLinkError("verified C-API export inventory is empty")
        if target_os_name(selected_target) == "darwin":
            from pcc.backend.darwin_c_library import extension_exports
            export_symbols = extension_exports(export_symbols)
    else:
        validate_pcc_self_link_surface(
            extra_link_args=extra_link_args,
            needs_native_extension_exports=False,
        )
    from pcc.backend.self_backend_target_match import is_aarch64_linux_triple, is_x86_64_linux_triple, is_x86_64_windows_triple
    linux_elf = is_aarch64_linux_triple(selected_target) or is_x86_64_linux_triple(selected_target)
    windows_pe = is_x86_64_windows_triple(selected_target)
    if linux_elf or windows_pe:
        from pcc.backend.owned_elf_link import link_inputs as link_elf_inputs
        from pcc.backend.owned_pe_link import link_inputs as link_pe_inputs
        from pcc.frontends.python.pipeline_targets import host_target_triple
        assembly = ([str(asm_path)] if asm_path else []) + [str(path) for path in pcc_asm_inputs]
        object_paths = [str(path) for path in pcc_native_object_inputs]
        archive_paths = [str(runtime_archive)] if runtime_archive else []
        for path in extra_link_inputs or ():
            if str(path).endswith((".a", ".lib")):
                archive_paths.append(str(path))
            else:
                object_paths.append(str(path))
        if pcc_internal_input_manifest and object_paths:
            # Extra external objects remain explicit; the manifest owns only
            # the internal input order. Merge them without a host helper.
            from pcc.backend.macho_internal_inputs import read_internal_input_manifest
            for kind, path in read_internal_input_manifest(pcc_internal_input_manifest):
                (assembly if kind == "ASM" else object_paths).append(path)
            pcc_internal_input_manifest = None
        if linux_elf:
            if function_map_path:
                link_elf_inputs(target=selected_target, output=str(tmp_out_path),
                                assembly=assembly, objects=object_paths, archives=archive_paths,
                                manifest=pcc_internal_input_manifest or "",
                                export_symbols=export_symbols,
                                expected_archive_identity=export_archive_identity,
                                coordinator_timing=coordinator_timing,
                                function_map_path=function_map_path)
            elif export_symbols:
                link_elf_inputs(target=selected_target, output=str(tmp_out_path),
                                assembly=assembly, objects=object_paths, archives=archive_paths,
                                manifest=pcc_internal_input_manifest or "",
                                export_symbols=export_symbols,
                                expected_archive_identity=export_archive_identity,
                                coordinator_timing=coordinator_timing)
            elif coordinator_timing is None:
                link_elf_inputs(target=selected_target, output=str(tmp_out_path),
                                assembly=assembly, objects=object_paths, archives=archive_paths,
                                manifest=pcc_internal_input_manifest or "")
            else:
                link_elf_inputs(target=selected_target, output=str(tmp_out_path),
                                assembly=assembly, objects=object_paths, archives=archive_paths,
                                manifest=pcc_internal_input_manifest or "",
                                coordinator_timing=coordinator_timing)
        else:
            link_pe_inputs(output=str(tmp_out_path), assembly=assembly,
                           objects=object_paths, archives=archive_paths,
                           manifest=pcc_internal_input_manifest or "")
        return
    if not linux_elf and _owned_macho_link_covers_surface(
        asm_path=asm_path,
        pcc_asm_inputs=pcc_asm_inputs,
        pcc_native_object_inputs=pcc_native_object_inputs,
        pcc_internal_input_manifest=pcc_internal_input_manifest,
        semantic_layout_policy=semantic_layout_policy,
        link_profile_path=link_profile_path,
    ):
        log(verbose, "pcc link (in-process owned Mach-O): " + str(tmp_out_path))
        if export_symbols:
            _owned_macho_link_in_process(
                asm_path=asm_path,
                pcc_asm_inputs=tuple(str(path) for path in pcc_asm_inputs),
                pcc_native_object_inputs=tuple(str(path) for path in pcc_native_object_inputs),
                runtime_archive=str(runtime_archive),
                extra_link_inputs=tuple(str(path) for path in (extra_link_inputs or ())),
                tmp_out_path=str(tmp_out_path),
                link_profile_path=link_profile_path,
                pcc_internal_input_manifest=pcc_internal_input_manifest,
                coordinator_timing=coordinator_timing,
                export_symbols=export_symbols,
            )
        elif coordinator_timing is None:
            _owned_macho_link_in_process(
                asm_path=asm_path,
                pcc_asm_inputs=tuple(str(path) for path in pcc_asm_inputs),
                pcc_native_object_inputs=tuple(
                    str(path) for path in pcc_native_object_inputs
                ),
                runtime_archive=(
                    None if runtime_archive is None else str(runtime_archive)
                ),
                extra_link_inputs=tuple(
                    str(path) for path in (extra_link_inputs or ())
                ),
                tmp_out_path=str(tmp_out_path),
                link_profile_path=link_profile_path,
                pcc_internal_input_manifest=pcc_internal_input_manifest,
            )
        else:
            _owned_macho_link_in_process(
                asm_path=asm_path,
                pcc_asm_inputs=tuple(str(path) for path in pcc_asm_inputs),
                pcc_native_object_inputs=tuple(
                    str(path) for path in pcc_native_object_inputs
                ),
                runtime_archive=(
                    None if runtime_archive is None else str(runtime_archive)
                ),
                extra_link_inputs=tuple(
                    str(path) for path in (extra_link_inputs or ())
                ),
                tmp_out_path=str(tmp_out_path),
                link_profile_path=link_profile_path,
                pcc_internal_input_manifest=pcc_internal_input_manifest,
                coordinator_timing=coordinator_timing,
            )
        if not os.path.isfile(tmp_out_path) or not os.access(tmp_out_path, os.X_OK):
            raise SelfBackendLinkError(
                "owned in-process link produced no executable output"
            )
        return
    if needs_native_extension_exports:
        raise SelfBackendLinkError("native-extension exports cannot fall back to a host link driver")
    if sys.implementation.name == "pcc":
        raise SelfBackendLinkError(
            "native self-link does not implement the requested link surface; "
            "host Python fallback is forbidden"
        )
    driver_name = "pcc_link_elf.py" if linux_elf else "pcc_link_macho.py"
    driver = os.path.join(repo_root_for_link(), "scripts", driver_name)
    if not os.path.isfile(driver):
        raise SelfBackendLinkError(f"pcc self-link driver is missing: {driver}")
    # A compiled pcc stage exposes itself as ``sys.executable``.  Treating
    # that native compiler as the Python owner for ``pcc_link_macho.py`` makes
    # it recursively parse the link driver's ``--out`` argument as a pcc CLI
    # option.  Resolve the host interpreter through the same source/install
    # policy used by every other frontend subprocess instead.
    host_python = str(host_python_command() or "").strip()
    if not host_python:
        raise SelfBackendLinkError(
            "pcc self-link mode requires a host Python executable"
        )
    if pcc_asm_inputs and pcc_native_object_inputs:
        raise SelfBackendLinkError(
            "pcc self-link cannot mix internal assembly and native objects"
        )
    if pcc_internal_input_manifest and (
        asm_path or pcc_asm_inputs or pcc_native_object_inputs
    ):
        raise SelfBackendLinkError(
            "ordered internal-input manifest cannot be combined with direct "
            "internal inputs"
        )
    if pcc_internal_input_manifest and linux_elf:
        raise SelfBackendLinkError(
            "ordered mixed internal inputs are implemented only by Mach-O"
        )
    internal_inputs = (
        pcc_native_object_inputs if pcc_native_object_inputs else pcc_asm_inputs
    )
    internal_input_flag = (
        "--native-object" if pcc_native_object_inputs else "--asm"
    )
    link_cmd = build_pcc_link_command(
        host_python=host_python,
        driver=driver,
        output=str(tmp_out_path),
        asm_path=asm_path,
        internal_asm_inputs=tuple(str(path) for path in internal_inputs),
        runtime_archive=(
            None if runtime_archive is None else str(runtime_archive)
        ),
        extra_link_inputs=tuple(str(path) for path in (extra_link_inputs or ())),
        internal_input_flag=internal_input_flag,
        internal_input_manifest=pcc_internal_input_manifest,
        semantic_layout_policy=semantic_layout_policy,
        profile_json=link_profile_path,
    )
    log(verbose, "pcc link: " + join_strings(link_cmd, " "))
    try:
        subprocess.run(link_cmd, check=True)
    except FileNotFoundError as exc:
        raise SelfBackendLinkError(
            f"pcc self-link host Python not found: {host_python}"
        ) from exc
    if not os.path.isfile(tmp_out_path) or not os.access(tmp_out_path, os.X_OK):
        raise SelfBackendLinkError(
            "pcc self-link driver returned success without an executable "
            "regular output file"
        )


def _link_ios_program(ir_texts, out_path, runtime_archive, target, extra_link_inputs) -> None:
    """Link against the verified archive for this precise Apple target."""
    from pcc.backend.macho_exec import link_executable
    from pcc.backend.macho_link import LinkError
    from pcc.backend.owned_object_emit import emit_owned_object

    if not runtime_archive:
        raise SelfBackendLinkError("iOS programs require a matching runtime archive")
    if os.path.realpath(runtime_archive) == os.path.realpath(out_path):
        raise SelfBackendLinkError("iOS program output aliases the runtime archive")
    try:
        objects = [emit_owned_object(str(text), target) for text in ir_texts]
        for _, data in validated_objects(extra_link_inputs, out_path=out_path, target_triple=target):
            objects.append(data)
        with open(runtime_archive, "rb") as stream:
            runtime = stream.read()
        image = link_executable(objects, archives=[runtime], target_triple=target)
        _write_executable(out_path, [image])
    except (LinkError, OSError, ValueError) as exc:
        raise SelfBackendLinkError("iOS link failed: " + str(exc)) from exc


def _link_wasm64_program(ir_texts, out_path, runtime_archive, target, *, unsupported) -> None:
    """Emit every module and write the program that ``out_path``'s suffix names."""
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.backend.wasm64_program import link_wasm64_program, package_wasm64_program

    if unsupported:
        raise SelfBackendLinkError("a wasm64 program takes no extension modules or other link inputs")
    if runtime_archive is None:
        raise SelfBackendLinkError("a wasm64 program needs the runtime archive of its target")
    objects = []
    for index, text in enumerate(ir_texts):
        objects.append(("module " + str(index), emit_owned_object(text, target)))
    module = link_wasm64_program(objects, runtime_archive)
    with open(out_path, "wb") as stream:
        stream.write(package_wasm64_program(module, out_path))


def link_ir_texts_run(
    ir_texts: list[str],
    out_path: str,
    runtime_archive: Optional[str],
    verbose: bool,
    *,
    needs_native_extension_exports: bool = False,
    extra_link_inputs: tuple[str, ...] = (),
    extra_link_args: tuple[str, ...] = (),
    tmp: str,
    profile,
    consume_ir_texts: bool = False,
    resolve_self_link_mode,
    validate_pcc_self_link_surface,
    profile_begin,
    profile_end,
    debug_dump_ir_texts,
    split_large_modules_enabled,
    split_threshold_bytes,
    emit_asm,
    emit_objects,
    runtime_archive_link_args,
    native_extension_export_flags,
    platform_link_flags,
    log,
    join_strings,
    run_self_link_command,
    finish_self_backend_executable,
    semantic_layout_enabled,
    write_semantic_layout_policy,
) -> None:
    from pcc.backend.self_backend_parse import parse_self_backend_target_triple
    from pcc.frontends.python.pipeline_targets import host_target_triple
    selected_target = ""
    for module_text in ir_texts:
        target = parse_self_backend_target_triple(str(module_text))
        if target == "unknown-unknown-unknown":
            target = host_target_triple()
        if selected_target and selected_target != target:
            raise SelfBackendLinkError("cannot link modules with different targets")
        selected_target = target
    from pcc.backend.self_backend_target_match import ios_deployment_version, is_wasm64_triple
    if ios_deployment_version(selected_target) is not None:
        if (needs_native_extension_exports or extra_link_args
                or resolve_self_link_mode() != "pcc"):
            raise SelfBackendLinkError("iOS requires an owned link without extensions or raw linker flags")
        _link_ios_program(ir_texts, out_path, runtime_archive, selected_target, extra_link_inputs)
        return
    if is_wasm64_triple(selected_target):
        _link_wasm64_program(
            [str(text) for text in ir_texts], out_path, runtime_archive, selected_target,
            unsupported=needs_native_extension_exports or bool(extra_link_inputs) or bool(extra_link_args),
        )
        return
    signature_owned_by_pcc = resolve_self_link_mode(
        needs_native_extension_exports=needs_native_extension_exports,
        extra_link_args=extra_link_args,
    ) == "pcc"
    if signature_owned_by_pcc and needs_native_extension_exports:
        if not native_extension_exports_supported(selected_target):
            raise SelfBackendLinkError(
                "native-extension imports require the owned Darwin arm64 or Linux loader"
            )
        if semantic_layout_enabled():
            raise SelfBackendLinkError("native-extension exports do not support semantic layout")
    # Owned Darwin and Linux links consume internal assembly.  Their drivers
    # encode directly into Mach-O/ELF objects; external object inputs remain an
    # explicit, separately labelled boundary.
    from pcc.backend.self_backend_target_match import target_os_name
    pcc_elf_link = signature_owned_by_pcc and target_os_name(selected_target) == "linux"
    link_profile = "link_self_pcc" if signature_owned_by_pcc else "link_self_cc"
    validate_pcc_self_link_surface(
        extra_link_args=extra_link_args,
        needs_native_extension_exports=needs_native_extension_exports,
        target_triple=selected_target,
    )
    export_pcc_capi = needs_native_extension_exports
    asm_modules: list[str] = []
    needs_subsections_via_symbols = False
    input_ir_texts: list[str] = []
    started = profile_begin(profile)
    for text in ir_texts:
        input_ir_texts.append(str(text))
    profile_end(profile, "link_self_normalize_ir", started)
    debug_dump_ir_texts(input_ir_texts)
    split_large_modules = split_large_modules_enabled()
    has_large_module = False
    started = profile_begin(profile)
    if split_large_modules:
        threshold = split_threshold_bytes()
        for ir_text in input_ir_texts:
            if len(ir_text) >= threshold:
                has_large_module = True
                break
    profile_end(profile, "link_self_split_scan", started)
    semantic_layout_policy = None
    if semantic_layout_enabled() and target_os_name(selected_target) == "darwin":
        if has_large_module and split_large_modules:
            raise SelfBackendLinkError(
                "Mach-O semantic layout does not yet own split-module symbol "
                "renaming; reduce the module or disable the opt-in layout pass"
            )
        semantic_layout_policy = str(
            os.path.join(tmp, "macho-semantic-layout-policy.json")
        )
        write_semantic_layout_policy(
            semantic_layout_policy, input_ir_texts
        )
    cc = str(os.environ.get("CC", "") or "").strip() or "cc"

    if len(input_ir_texts) == 1 and not has_large_module and not pcc_elf_link:
        started = profile_begin(profile)
        host_results = [emit_asm(input_ir_texts[0], tmp, 0)]
        profile_end(profile, "link_self_emit_asm_host", started)
        if consume_ir_texts:
            input_ir_texts.clear()
            ir_texts.clear()
            module_text = ""
            text = ""
            ir_text = ""
    else:
        started = profile_begin(profile)
        if consume_ir_texts:
            # Drop dead loop aliases, especially target validation's last
            # text. The original and normalized batches remain available for
            # unsupported/in-process fallback until the worker route commits.
            module_text = ""
            text = ""
            ir_text = ""

            def release_owned_ir_texts():
                ir_texts.clear()

            object_results = emit_objects(
                input_ir_texts,
                tmp,
                cc,
                split_large_modules=split_large_modules and has_large_module,
                profile=profile,
                internal_link=signature_owned_by_pcc,
                consume_ir_texts=True,
                release_ir_texts=release_owned_ir_texts,
            )
        else:
            object_results = emit_objects(
                input_ir_texts,
                tmp,
                cc,
                split_large_modules=split_large_modules and has_large_module,
                profile=profile,
                internal_link=signature_owned_by_pcc,
            )
        profile_end(profile, "link_self_emit_objects_host", started)
        if consume_ir_texts:
            input_ir_texts.clear()
            ir_texts.clear()
            module_text = ""
            text = ""
            ir_text = ""
        obj_paths: list[str] = []
        for target_id, obj_path in object_results:
            if target_id == "self-aarch64-darwin-v0":
                needs_subsections_via_symbols = True
            obj_paths.append(obj_path)
        tmp_out_path = out_path + ".tmp"
        cmd = [cc] + obj_paths + list(extra_link_inputs)
        if runtime_archive is not None:
            cmd.extend(runtime_archive_link_args_for_owner(
                runtime_archive, export_pcc_capi, owned_link=signature_owned_by_pcc,
                reference_link_args=runtime_archive_link_args,
            ))
        cmd.extend(["-o", tmp_out_path, "-lm"])
        cmd.extend(extra_link_args)
        cmd.extend(native_extension_export_flags(export_pcc_capi))
        if sys.platform == "darwin" and needs_subsections_via_symbols:
            cmd.append("-Wl,-dead_strip")
        cmd.extend(platform_link_flags())
        log(verbose, "self link: " + join_strings(cmd, " "))
        # Emit workers assemble owned-link modules into packed native objects
        # (``.pco``); the in-process fallback still hands over assembly.
        owned_objects_packed = bool(obj_paths)
        for obj_path in obj_paths:
            if not obj_path.endswith(".pco"):
                owned_objects_packed = False
                break
        try:
            total_started = profile_begin(profile)
            started = profile_begin(profile)
            run_self_link_command(
                cmd,
                None,
                tmp_out_path,
                runtime_archive,
                extra_link_inputs,
                verbose,
                extra_link_args=extra_link_args,
                needs_native_extension_exports=export_pcc_capi,
                pcc_asm_inputs=(
                    tuple(obj_paths)
                    if signature_owned_by_pcc and not owned_objects_packed
                    else ()
                ),
                pcc_native_object_inputs=(
                    tuple(obj_paths)
                    if signature_owned_by_pcc and owned_objects_packed
                    else ()
                ),
                semantic_layout_policy=semantic_layout_policy,
                target_triple=selected_target,
            )
            profile_end(profile, link_profile + "_driver", started)
            finish_self_backend_executable(
                tmp_out_path,
                out_path,
                profile,
                signature_owned_by_pcc=signature_owned_by_pcc,
            )
            profile_end(profile, link_profile, total_started)
        except FileNotFoundError as exc:
            raise SelfBackendLinkError(
                f"{cc} not found on PATH; cannot link Python frontend output"
            ) from exc
        except subprocess.CalledProcessError as exc:
            raise SelfBackendLinkError(
                "self backend link failed: " + _failed_process_detail(exc)
            ) from exc
        return

    started = profile_begin(profile)
    for target_id, asm_text in host_results:
        asm_lines = asm_text.splitlines()
        if asm_lines and asm_lines[-1] == ".subsections_via_symbols":
            asm_lines = asm_lines[:-1]
        if target_id == "self-aarch64-darwin-v0":
            needs_subsections_via_symbols = True
        asm_modules.append("\n".join(asm_lines).strip())

    asm_text = "\n\n".join(fragment for fragment in asm_modules if fragment)
    if needs_subsections_via_symbols:
        asm_text += "\n.subsections_via_symbols\n"
    asm_path = str(os.path.join(tmp, "self_backend.s"))
    with open(asm_path, "w", encoding="utf-8") as stream:
        stream.write(asm_text)
    profile_end(profile, "link_self_asm_join_write", started)
    link_input = asm_path
    if not signature_owned_by_pcc:
        from pcc.frontends.python.pipeline_self_backend_emit import write_aarch64_linux_reference_object
        object_path = str(os.path.join(tmp, "self_backend.o"))
        if write_aarch64_linux_reference_object(target_id, asm_text, object_path):
            link_input = object_path
    tmp_out_path = out_path + ".tmp"
    cmd = [cc, link_input, *extra_link_inputs, "-o", tmp_out_path, "-lm"]
    cmd.extend(extra_link_args)
    cmd.extend(native_extension_export_flags(export_pcc_capi))
    if sys.platform == "darwin" and needs_subsections_via_symbols:
        cmd.append("-Wl,-dead_strip")
    cmd.extend(platform_link_flags())
    if runtime_archive is not None:
        cmd[2:2] = runtime_archive_link_args_for_owner(
            runtime_archive, export_pcc_capi, owned_link=signature_owned_by_pcc,
            reference_link_args=runtime_archive_link_args,
        )
    log(verbose, "self link: " + join_strings(cmd, " "))
    try:
        total_started = profile_begin(profile)
        started = profile_begin(profile)
        run_self_link_command(
            cmd,
            asm_path,
            tmp_out_path,
            runtime_archive,
            extra_link_inputs,
            verbose,
            extra_link_args=extra_link_args,
            needs_native_extension_exports=export_pcc_capi,
            semantic_layout_policy=semantic_layout_policy,
            target_triple=selected_target,
        )
        profile_end(profile, link_profile + "_driver", started)
        finish_self_backend_executable(
            tmp_out_path,
            out_path,
            profile,
            signature_owned_by_pcc=signature_owned_by_pcc,
        )
        profile_end(profile, link_profile, total_started)
    except FileNotFoundError as exc:
        raise SelfBackendLinkError(
            f"{cc} not found on PATH; cannot link Python frontend output"
        ) from exc
    except subprocess.CalledProcessError as exc:
        # Guarded read: an unguarded `exc.returncode` here raised
        # AttributeError while reporting the failure under pcc1.
        raise SelfBackendLinkError(
            "self backend link failed: " + _failed_process_detail(exc)
        ) from exc


def link_ir_texts(
    ir_texts: list[str],
    out_path: str,
    runtime_archive: Optional[str],
    verbose: bool,
    *,
    needs_native_extension_exports: bool = False,
    extra_link_inputs: tuple[str, ...] = (),
    extra_link_args: tuple[str, ...] = (),
    tmp_dir: Optional[str] = None,
    profile: Optional[dict] = None,
    consume_ir_texts: bool = False,
    link_run,
) -> None:
    normalized_out = str(out_path)
    normalized_runtime = (
        None if runtime_archive is None else str(runtime_archive)
    )

    if tmp_dir is None:
        with tempfile.TemporaryDirectory(prefix="pcc_py_self_") as tmp:
            link_run(
                ir_texts,
                normalized_out,
                normalized_runtime,
                verbose,
                needs_native_extension_exports=needs_native_extension_exports,
                extra_link_inputs=extra_link_inputs,
                extra_link_args=extra_link_args,
                tmp=tmp,
                profile=profile,
                consume_ir_texts=consume_ir_texts,
            )
        return
    link_run(
        ir_texts,
        normalized_out,
        normalized_runtime,
        verbose,
        needs_native_extension_exports=needs_native_extension_exports,
        extra_link_inputs=extra_link_inputs,
        extra_link_args=extra_link_args,
        tmp=str(tmp_dir),
        profile=profile,
        consume_ir_texts=consume_ir_texts,
    )

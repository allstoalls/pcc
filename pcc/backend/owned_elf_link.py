"""In-process Linux linker used by host pcc and native pcc stages."""

import os
import hashlib

from .elf_x86_64 import (
    EM_AARCH64, EM_X86_64, ElfError, _global_state, _link_static_executable_image,
    parse_static_executable,
)
from .linux_c_library import exports_for_libraries
from .owned_elf_inputs import ElfInputStore, file_sha256
from .macho_internal_inputs import read_internal_input_manifest
from .self_backend_target_match import is_aarch64_linux_triple, is_x86_64_linux_triple
from pcc.tools.compiler_identity import image_seal


_IMAGE_CHUNK_BYTES = 1024 * 1024


def _image_chunks(image: bytearray):
    # Native file.write and hashlib each snapshot bytearray inputs. Publish
    # bounded immutable copies so both APIs retain bytes without another copy.
    for offset in range(0, len(image), _IMAGE_CHUNK_BYTES):
        yield bytes(image[offset:offset + _IMAGE_CHUNK_BYTES])


def _write_image_chunks(stream, image: bytearray) -> None:
    for chunk in _image_chunks(image):
        position = 0
        while position < len(chunk):
            count = stream.write(chunk[position:])
            if count is None or count <= 0 or count > len(chunk) - position:
                raise OSError("owned ELF image write made invalid progress")
            position += count


def _image_sha256(image: bytearray) -> str:
    digest = hashlib.sha256()
    for chunk in _image_chunks(image):
        digest.update(chunk)
    return digest.hexdigest()


def assemble(text: str, target: str, *, phase_timing=None):
    # Keep each lazy import and its call in the same target branch. Native
    # lowering must not merge different providers under one callable name.
    if is_aarch64_linux_triple(target):
        from .arm64_elf_driver import assemble_file as assemble_aarch64
        return assemble_aarch64(text)
    elif is_x86_64_linux_triple(target):
        from .x86_64_asm_driver import assemble_file as assemble_x86_64
        if phase_timing is not None:
            return assemble_x86_64(text, phase_timing=phase_timing)
        return assemble_x86_64(text)
    else:
        raise ElfError("unsupported owned ELF target: " + target)


def assemble_position_independent(ir_text: str, target: str):
    """Assemble one prepared unit whose code may load at any address."""
    if is_x86_64_linux_triple(target):
        from .self_backend_x86_64_linux import _emit_x86_64_module
        return assemble(_emit_x86_64_module(ir_text, pic=True), target)
    from .self_backend_dispatch import emit_self_asm
    return assemble(emit_self_asm(ir_text, target), target)


def _thread_pointer_object(target: str):
    if is_aarch64_linux_triple(target):
        text = """.section __TEXT,__text,regular,pure_instructions
.globl pcc_linux_set_thread_pointer
pcc_linux_set_thread_pointer:
  msr tpidr_el0, x0
  mov x0, #0
  ret
"""
    else:
        text = """.intel_syntax noprefix
.text
.globl pcc_linux_set_thread_pointer
.type pcc_linux_set_thread_pointer, @function
pcc_linux_set_thread_pointer:
  mov rsi, rdi
  mov edi, 4098
  mov eax, 158
  syscall
  ret
.size pcc_linux_set_thread_pointer, .-pcc_linux_set_thread_pointer
"""
    return assemble(text, target)


def _write_function_map(stream, image: bytearray, target: str,
                        ranges: list[tuple], store: ElfInputStore,
                        explicit_count: int) -> None:
    # Stream individual rows rather than keeping a second giant JSON tree or
    # text copy alive with the executable. Sorting scalar rows is diagnostic
    # only. Equal or overlapping physical ranges remain separate identities.
    import json
    stream.write(json.dumps({
        "schema": "pcc.owned-elf-function-map.v1", "target": target,
        "image_sha256": _image_sha256(image), "image_bytes": len(image),
        "function_count": len(ranges),
    }) + "\n")
    ranges.sort()
    for (start, object_index, symbol_index, end, file_offset, section_index,
         binding, name, section_name, source_index) in ranges:
        origin_sha256 = ""
        origin_offset = 0
        if 0 <= source_index < len(store.sources):
            source = store.sources[source_index]
            origin_label = source.label
            origin_sha256 = source.sha256
            origin_offset = source.offset
        elif source_index == -1 and object_index == explicit_count:
            origin_label = "linker-synthesized:thread-pointer"
        elif source_index == -1 and object_index == explicit_count + 1:
            origin_label = "linker-synthesized:thread-intrinsics"
        else:
            raise ElfError("function map has unknown physical source owner")
        stream.write(json.dumps({
            "start": start, "end": end, "file_offset": file_offset,
            "object_index": object_index, "symbol_index": symbol_index,
            "section_index": section_index, "section_name": section_name,
            "binding": binding, "name": name, "origin_label": origin_label,
            "origin_sha256": origin_sha256, "origin_offset": origin_offset,
        }) + "\n")


def _native_image(target: str, ordered, archives, entry: str,
                  expected_archive_identity: tuple, coordinator_timing):
    """The image linked from the raw input tables, or None when the general
    linker must do it, be it for its diagnostics or on a hosted compiler."""
    from . import elf_native_link
    if not ordered or not elf_native_link.available() or any(kind != "PCO" for kind, _path in ordered):
        return None
    from .linux_thread_intrinsics import assembly as thread_assembly
    started = 0
    if coordinator_timing is not None:
        started = coordinator_timing.begin("elf_link_image")
    image = None
    try:
        payloads = []
        for path in archives:
            with open(path, "rb") as stream:
                payloads.append(stream.read())
            if (expected_archive_identity and path == expected_archive_identity[0]
                    and hashlib.sha256(payloads[-1]).hexdigest() != expected_archive_identity[1]):
                return None
        arm = is_aarch64_linux_triple(target)
        image = elf_native_link.link_image(
            [path for _kind, path in ordered],
            [_thread_pointer_object(target), assemble(thread_assembly(arm), target)],
            payloads, entry=entry, machine=EM_AARCH64 if arm else EM_X86_64,
        )
    except (elf_native_link.Unproven, ElfError, OSError):
        image = None
    finally:
        if coordinator_timing is not None:
            coordinator_timing.complete("elf_link_image", started)
    return image


def link_inputs(*, target: str, output: str, assembly=(), objects=(),
                archives=(), manifest: str = "", entry: str = "_start",
                map_path: str = "", coordinator_timing=None,
                export_symbols=(), expected_archive_identity=(),
                function_map_path: str = "") -> None:
    if not (is_aarch64_linux_triple(target) or is_x86_64_linux_triple(target)):
        raise ElfError("unsupported owned ELF target: " + target)
    if not isinstance(export_symbols, (list, tuple)):
        raise ElfError("host exports must be an ordered symbol sequence")
    export_symbols = tuple(export_symbols)
    archives = list(archives)
    if expected_archive_identity != ():
        if (not isinstance(expected_archive_identity, tuple)
                or len(expected_archive_identity) != 2
                or not isinstance(expected_archive_identity[0], str)
                or not isinstance(expected_archive_identity[1], str)
                or expected_archive_identity[0] not in archives
                or len(expected_archive_identity[1]) != 64
                or any(char not in "0123456789abcdef" for char in expected_archive_identity[1])):
            raise ElfError("invalid expected ELF archive identity")
    if manifest and (assembly or objects):
        raise ElfError("manifest cannot be mixed with direct internal inputs")
    manifest_hash = file_sha256(manifest) if manifest else ""
    ordered = read_internal_input_manifest(manifest) if manifest else (
        [("ASM", path) for path in assembly] + [("PCO", path) for path in objects]
    )
    if map_path:
        protected = [output, output + ".pcc-link.tmp", manifest] + [path for _kind, path in ordered] + archives
        if any(path and os.path.realpath(candidate) == os.path.realpath(path)
               for candidate in (map_path, map_path + ".pcc-link.tmp")
               for path in protected):
            raise ElfError("link map output aliases an input or executable")
    if function_map_path:
        # Native os.path does not provide samefile. Requiring fresh names
        # rejects pre-existing hardlinks and dangling symlinks without an
        # identity API; realpath protects future output/temporary names.
        if not is_x86_64_linux_triple(target):
            raise ElfError("function map requires owned x86-64 Linux")
        function_temporary = function_map_path + ".pcc-link.tmp"
        function_protected = [output, output + ".pcc-link.tmp", manifest]
        function_protected += [path for _kind, path in ordered] + archives
        if map_path:
            function_protected += [map_path, map_path + ".pcc-link.tmp"]
        if any(os.path.lexists(candidate) or any(
                path and os.path.realpath(candidate) == os.path.realpath(path)
                for path in function_protected)
                for candidate in (function_map_path, function_temporary)):
            raise ElfError("function map requires fresh non-aliasing output paths")
    protected_inputs = [manifest] + [path for _kind, path in ordered] + archives
    if any(path and os.path.realpath(candidate) == os.path.realpath(path)
           for candidate in (output, output + ".pcc-link.tmp")
           for path in protected_inputs):
        raise ElfError("link output aliases an input")
    selections = [] if map_path else None
    function_ranges = [] if function_map_path else None
    store = None
    image = None
    verify_started = 0
    if not (map_path or function_map_path or export_symbols):
        image = _native_image(target, ordered, archives, entry,
                              expected_archive_identity, coordinator_timing)
    if image is not None:
        if coordinator_timing is not None:
            verify_started = coordinator_timing.begin("elf_verify_inputs")
    else:
        stage_started = 0
        if coordinator_timing is not None:
            stage_started = coordinator_timing.begin("elf_stage_inputs")
        store = ElfInputStore(target, archives)
        inputs = [store.stage(path, kind=kind) for kind, path in ordered]
        if not inputs:
            raise ElfError("owned ELF link requires an input")
        expected = EM_AARCH64 if is_aarch64_linux_triple(target) else 62
        if any(obj.machine != expected for obj in inputs):
            raise ElfError("input machine differs from selected ELF target")
        inputs.append(_thread_pointer_object(target))
        from .linux_thread_intrinsics import assembly as thread_assembly
        inputs.append(assemble(thread_assembly(expected == EM_AARCH64), target))
        library_exports = exports_for_libraries(
            _global_state(inputs)[1], expected, extensions=bool(export_symbols))
        export_symbols += tuple(name for name in library_exports if name not in export_symbols)
        if coordinator_timing is not None:
            coordinator_timing.complete("elf_stage_inputs", stage_started)
        image_started = 0
        if coordinator_timing is not None:
            image_started = coordinator_timing.begin("elf_link_image")
        try:
            if function_ranges is not None:
                image = _link_static_executable_image(
                    inputs, entry=entry, archive_selections=selections, _input_store=store,
                    coordinator_timing=coordinator_timing, export_symbols=export_symbols,
                    function_ranges=function_ranges,
                )
            elif export_symbols:
                image = _link_static_executable_image(
                    inputs, entry=entry, archive_selections=selections, _input_store=store,
                    coordinator_timing=coordinator_timing, export_symbols=export_symbols,
                )
            elif coordinator_timing is not None:
                image = _link_static_executable_image(
                    inputs, entry=entry, archive_selections=selections, _input_store=store,
                    coordinator_timing=coordinator_timing,
                )
            else:
                image = _link_static_executable_image(
                    inputs, entry=entry, archive_selections=selections, _input_store=store,
                )
            if coordinator_timing is not None:
                coordinator_timing.complete("elf_link_image", image_started)
        finally:
            verify_started = 0
            if coordinator_timing is not None:
                verify_started = coordinator_timing.begin("elf_verify_inputs")
            store.clear()
        store.verify()
        if expected_archive_identity:
            expected_path, expected_hash = expected_archive_identity
            # The inventory verifier ran before staging. Bind that verified archive
            # to the exact bytes consumed, not only to the pathname it once occupied.
            if len(store.archive_hashes) != len(archives):
                raise ElfError("verified ELF archive was not staged")
            for path, digest in zip(archives, store.archive_hashes):
                if path == expected_path and digest != expected_hash:
                    raise ElfError("verified ELF archive identity changed before staging: " + path)
    if manifest and file_sha256(manifest) != manifest_hash:
        raise ElfError("staged ELF manifest identity changed: " + manifest)
    parse_static_executable(image)
    image.extend(image_seal(image))
    if coordinator_timing is not None:
        coordinator_timing.complete("elf_verify_inputs", verify_started)
    map_text = ""
    if map_path:
        # These names come from the very selection that produced the image.
        # Preserve the actual parent archive identity; never invent a C-only
        # archive alias or manufacture a host-linker map.
        if any(store.duplicate_member_names):
            raise ElfError("link map cannot identify duplicate archive member names")
        lines = ["# pcc owned ELF link map v1", "# target " + target, "# entry " + entry,
                 "# image sha256=" + _image_sha256(image)]
        for index, member in selections:
            lines.append(str(archives[index]) + "(" + member + ")"
                         + " archive_sha256=" + store.archive_hashes[index]
                         + " member_sha256=" + store.member_hashes[index][member])
        map_text = "\n".join(lines) + "\n"
    temporary = output + ".pcc-link.tmp"
    write_started = 0
    if coordinator_timing is not None:
        write_started = coordinator_timing.begin("elf_write_image")
    function_temporary_owned = False
    try:
        if function_ranges is not None:
            with open(function_temporary, "x", encoding="utf-8") as stream:
                function_temporary_owned = True
                _write_function_map(stream, image, target, function_ranges,
                                    store, len(ordered))
        with open(temporary, "wb") as stream:
            _write_image_chunks(stream, image)
        os.chmod(temporary, 0o755)
        os.replace(temporary, output)
        if map_path:
            map_temporary = map_path + ".pcc-link.tmp"
            try:
                with open(map_temporary, "w", encoding="utf-8") as stream:
                    stream.write(map_text)
                os.replace(map_temporary, map_path)
            finally:
                if os.path.exists(map_temporary):
                    os.unlink(map_temporary)
        if function_ranges is not None:
            if os.path.lexists(function_map_path):
                raise ElfError("function map output appeared during link")
            os.replace(function_temporary, function_map_path)
            function_temporary_owned = False
    finally:
        if function_temporary_owned:
            os.unlink(function_temporary)
        if os.path.exists(temporary):
            os.unlink(temporary)
    if coordinator_timing is not None:
        coordinator_timing.complete("elf_write_image", write_started)

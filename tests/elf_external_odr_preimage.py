"""Authenticate the complete ELF ODR delta before older source-proof layers.

The two hunks are the complete ``elf_x86_64.py`` change from
c2ac2459a117f89a64dc78648e9fddd4624b255e to
91658d8f1fddce2bcba3ee3f942419adb9cee06a. Both whole LF owners are pinned.
This is test-reference source restoration, not a production linker adapter:
current link comparisons still call the unchanged current ELF implementation.
No compiler, linker or production module is imported here.
"""

import hashlib

from tests.elf_staged_link_preimage import without_staged_link_changes

from tests.elf_function_map_preimage import OWNER_SHA256 as FUNCTION_MAP_OWNER_SHA256
from tests.elf_unwind_section_preimage import (
    OWNER_SHA256 as UNWIND_OWNER_SHA256, FILE_OWNER_SHA256, without_unwind_section,
)


OWNER_SHA256 = "a99b05a0a491a2c48ab9dedb53d01544aec6fa8cb752bbd3e0afd77e88b4d3a6"
BASE_OWNER_SHA256 = "74d0f5db1fb1507526fe460f66416dd2a6fd9fd4c704a5bb2e2bb03aa0e2f864"
OWNER_REVERSE_EDITS = (
    (
        '''    for section in obj.sections:
        if section.name in (".eh_frame", ".debug_frame", ".pcc_stackmaps"):
            for relocation in section.relocations:
                target = obj.symbols[relocation.symbol_index]
                if (target.binding == STB_WEAK
                        and target.section_index != SHN_UNDEF):
                    raise ElfError("weak function metadata requires a physical local anchor")
        if section.name != ".pcc_stackmaps":
            continue
''',
        '''    for section in obj.sections:
        if section.name != ".pcc_stackmaps":
            continue
''',
    ),
    (
        '''    symbol = objects[object_index].symbols[symbol_index]
    if symbol.binding == STB_LOCAL or (symbol.section_index != SHN_UNDEF and symbol.binding != STB_WEAK):
        return ("local", (object_index, symbol_index))
    if symbol.name in definitions:
''',
        '''    symbol = objects[object_index].symbols[symbol_index]
    if symbol.binding == STB_LOCAL or symbol.section_index != SHN_UNDEF:
        return ("local", (object_index, symbol_index))
    if symbol.name in definitions:
''',
    ),
)


PUBLICATION_OWNER_SHA256 = 'a403e949c9c705922f7d827283304671be3dcb67a5eba821715ff49724384dbc'
PUBLICATION_BASE_SHA256 = '4a1bcf676875128a38c2148dbacc757b7e520996e0deb3cb04f9161226b8a91a'
PUBLICATION_REVERSE_EDITS = (
    ('from .precise_stackmap import (\n    ARCH_X86_64,\n    ARCH_AARCH64,\n    PRECISE_STACKMAP_TABLE_SYMBOL,\n    merge_stack_map_payloads,\n    PreciseStackMapError,\n    _FUNCTION as _STACK_MAP_FUNCTION,\n    function_address_offsets,\n',
     'from .precise_stackmap import (\n    ARCH_X86_64,\n    ARCH_AARCH64,\n    PreciseStackMapError,\n    _FUNCTION as _STACK_MAP_FUNCTION,\n    function_address_offsets,\n'),
    ('        return False\n\n\ndef _plan_published_stackmaps(objects):\n    """Bind the merged wire table to exact source-object function targets.\n\n    Raw per-object stack-map sections are not copied into a publishing\n    executable.  The final address offsets belong only to the merged table.\n    Local function symbols retain their source object identity.\n    """\n    payloads = []\n    bindings = {}\n    for object_index, obj in enumerate(objects):\n        for section in obj.sections:\n            if section.name != ".pcc_stackmaps":\n                continue\n            payload = section.data\n            payloads.append(payload)\n            offsets = set(function_address_offsets(payload))\n            for relocation in section.relocations:\n                if relocation.offset not in offsets:\n                    raise ElfError("unexpected stack-map publication relocation")\n                identity = _STACK_MAP_FUNCTION.unpack_from(payload, relocation.offset - 8)[0]\n                if identity in bindings:\n                    raise ElfError("duplicate published stack-map function id")\n                symbol = obj.symbols[relocation.symbol_index]\n                if identity != function_id(symbol.name):\n                    raise ElfError("published stack-map function identity differs")\n                bindings[identity] = (object_index, relocation.symbol_index)\n    if not payloads or not bindings:\n        raise ElfError("published precise stack-map table has no input maps")\n    try:\n        merged, addresses = merge_stack_map_payloads(tuple(payloads))\n    except PreciseStackMapError as exc:\n        raise ElfError("merged ELF stack-map table is invalid: " + str(exc)) from exc\n    if len(addresses) != len(bindings) or {identity for identity, _ in addresses} != set(bindings):\n        raise ElfError("published stack-map address coverage differs")\n    return merged, tuple((offset, bindings[identity][0], bindings[identity][1])\n                         for identity, offset in addresses)\n\n\ndef _link_static_executable_image(\n    objects: list[ElfObject],\n    *,\n',
     '        return False\n\n\ndef _link_static_executable_image(\n    objects: list[ElfObject],\n    *,\n'),
    ('        # that never reference this reserved anchor remain byte-identical.\n        objects.append(host_export_object((), machine=machine))\n        definitions, undefined = _global_state(objects)\n    if PRECISE_STACKMAP_TABLE_SYMBOL in definitions:\n        raise ElfError("reserved precise stack-map table anchor must be linker-owned")\n    publish_stackmaps = PRECISE_STACKMAP_TABLE_SYMBOL in undefined\n    published_payload = b""\n    published_bindings = ()\n    if publish_stackmaps:\n        published_payload, published_bindings = _plan_published_stackmaps(objects)\n        objects.append(ElfObject((), (\n            ElfSymbol.null(),\n            ElfSymbol(PRECISE_STACKMAP_TABLE_SYMBOL, SHN_ABS, 0, 0, STB_GLOBAL, STT_NOTYPE),\n        ), machine))\n        definitions, undefined = _global_state(objects)\n    if undefined:\n        raise ElfError("undefined static ELF symbols: " + ", ".join(sorted(undefined)))\n    if export_symbols:\n',
     '        # that never reference this reserved anchor remain byte-identical.\n        objects.append(host_export_object((), machine=machine))\n        definitions, undefined = _global_state(objects)\n    if undefined:\n        raise ElfError("undefined static ELF symbols: " + ", ".join(sorted(undefined)))\n    if export_symbols:\n'),
    ('    alloc_sections: list[tuple[int, int, ElfSection]] = []\n    for object_index, obj in enumerate(objects):\n        for section_index, section in enumerate(obj.sections, start=1):\n            if publish_stackmaps and section.name == ".pcc_stackmaps":\n                continue\n            if not section.flags & SHF_ALLOC:\n                if section.relocations:\n                    raise ElfError(f"non-alloc section {section.name!r} carries relocations")\n',
     '    alloc_sections: list[tuple[int, int, ElfSection]] = []\n    for object_index, obj in enumerate(objects):\n        for section_index, section in enumerate(obj.sections, start=1):\n            if not section.flags & SHF_ALLOC:\n                if section.relocations:\n                    raise ElfError(f"non-alloc section {section.name!r} carries relocations")\n'),
    ('\n    has_rw = bool(rw_file_sections or tdata_sections or tbss_sections or bss_sections or got_identities)\n    has_tls = bool(tdata_sections or tbss_sections)\n    phnum = 1 + int(has_rw) + int(has_tls) + int(bool(metadata_sections or publish_stackmaps))\n    header_bytes = _ELF_HEADER.size + phnum * _PROGRAM_HEADER.size\n    placements: dict[tuple[int, int], _Placement] = {}\n\n',
     '\n    has_rw = bool(rw_file_sections or tdata_sections or tbss_sections or bss_sections or got_identities)\n    has_tls = bool(tdata_sections or tbss_sections)\n    phnum = 1 + int(has_rw) + int(has_tls) + int(bool(metadata_sections))\n    header_bytes = _ELF_HEADER.size + phnum * _PROGRAM_HEADER.size\n    placements: dict[tuple[int, int], _Placement] = {}\n\n'),
    ('    metadata_file_start = 0\n    metadata_file_end = 0\n    metadata_address_start = 0\n    if metadata_sections or publish_stackmaps:\n        # Metadata is read-only and may be much larger than the signed PC-relative\n        # window. Keep code, constants and writable globals together first.\n        # File and virtual positions differ when the RW segment ends in BSS.\n        metadata_align = max(_PAGE, max((item[2].align for item in metadata_sections), default=8))\n        metadata_file_start = _align(max(rx_file_end, rw_file_end), metadata_align)\n        metadata_address_start = _align(max(rx_file_end, rw_memory_end), metadata_align)\n        cursor = metadata_file_start\n',
     '    metadata_file_start = 0\n    metadata_file_end = 0\n    metadata_address_start = 0\n    if metadata_sections:\n        # Metadata is read-only and may be much larger than the signed PC-relative\n        # window. Keep code, constants and writable globals together first.\n        # File and virtual positions differ when the RW segment ends in BSS.\n        metadata_align = max(_PAGE, max(item[2].align for item in metadata_sections))\n        metadata_file_start = _align(max(rx_file_end, rw_file_end), metadata_align)\n        metadata_address_start = _align(max(rx_file_end, rw_memory_end), metadata_align)\n        cursor = metadata_file_start\n'),
    ('            )\n            cursor += section.size\n            address_cursor += section.size\n        if publish_stackmaps:\n            cursor += len(published_payload)\n        metadata_file_end = cursor\n    image_size = max(rx_file_end, rw_file_end, metadata_file_end, header_bytes)\n    if coordinator_timing is not None:\n',
     '            )\n            cursor += section.size\n            address_cursor += section.size\n        metadata_file_end = cursor\n    image_size = max(rx_file_end, rw_file_end, metadata_file_end, header_bytes)\n    if coordinator_timing is not None:\n'),
    ('            continue\n        placement = placements[(object_index, section_index)]\n        image[placement.file_offset:placement.file_offset + section.size] = section.data\n\n    if publish_stackmaps:\n        image[metadata_file_start:metadata_file_end] = published_payload\n        published_payload = b""\n\n    if veneer_pools:\n        from .elf_aarch64_relocations import initialize_veneer_pool\n',
     '            continue\n        placement = placements[(object_index, section_index)]\n        image[placement.file_offset:placement.file_offset + section.size] = section.data\n\n    if veneer_pools:\n        from .elf_aarch64_relocations import initialize_veneer_pool\n'),
    ('        coordinator_timing.complete("elf_image_allocate_copy", image_phase_started)\n        image_phase_started = coordinator_timing.begin("elf_image_resolve_relocate")\n    boundaries = {}\n    if publish_stackmaps:\n        boundaries[PRECISE_STACKMAP_TABLE_SYMBOL] = base_address + metadata_address_start\n    for family in ("init", "fini"):\n        selected = [item for item in alloc_sections if item[2].name.startswith("." + family + "_array")]\n        begin = min((placements[(oi, si)].address for oi, si, sec in selected), default=0)\n',
     '        coordinator_timing.complete("elf_image_allocate_copy", image_phase_started)\n        image_phase_started = coordinator_timing.begin("elf_image_resolve_relocate")\n    boundaries = {}\n    for family in ("init", "fini"):\n        selected = [item for item in alloc_sections if item[2].name.startswith("." + family + "_array")]\n        begin = min((placements[(oi, si)].address for oi, si, sec in selected), default=0)\n'),
    ('        image_phase_started = coordinator_timing.begin("elf_image_finalize")\n    if _input_store is not None:\n        _input_store.clear()\n    if publish_stackmaps:\n        for offset, object_index, symbol_index in published_bindings:\n            address, _symbol = resolve_symbol(object_index, symbol_index)\n            _write_int(image, metadata_file_start + offset, address, 64, False)\n        try:\n            validate_stack_map_payload(\n                bytes(image[metadata_file_start:metadata_file_end]),\n                expected_arch=ARCH_AARCH64 if machine == EM_AARCH64 else ARCH_X86_64,\n                final_image=True,\n            )\n        except PreciseStackMapError as exc:\n            raise ElfError("invalid published ELF stack-map table: " + str(exc)) from exc\n\n    # Validate the exact bytes that will become executable metadata after all\n    # function-address relocations have been applied.  The final ET_EXEC drops\n    # section headers, so this is the last owned publication boundary at which\n',
     '        image_phase_started = coordinator_timing.begin("elf_image_finalize")\n    if _input_store is not None:\n        _input_store.clear()\n    # Validate the exact bytes that will become executable metadata after all\n    # function-address relocations have been applied.  The final ET_EXEC drops\n    # section headers, so this is the last owned publication boundary at which\n'),
    ('            base_address + tls_file_start, tls_file_end - tls_file_start,\n            tls_memory_end - tls_file_start, tls_align,\n        ))\n    if metadata_sections or publish_stackmaps:\n        program_headers.append(_PROGRAM_HEADER.pack(\n            PT_LOAD, PF_R, metadata_file_start,\n            base_address + metadata_address_start,\n',
     '            base_address + tls_file_start, tls_file_end - tls_file_start,\n            tls_memory_end - tls_file_start, tls_align,\n        ))\n    if metadata_sections:\n        program_headers.append(_PROGRAM_HEADER.pack(\n            PT_LOAD, PF_R, metadata_file_start,\n            base_address + metadata_address_start,\n'),
)


def without_external_odr(source):
    """Restore only the authenticated parent; reject partial or unknown owners."""
    source = without_staged_link_changes(source)
    digest = hashlib.sha256(source.encode()).hexdigest()
    if digest == PUBLICATION_OWNER_SHA256:
        for changed, original in reversed(PUBLICATION_REVERSE_EDITS):
            assert source.count(changed) == 1
            source = source.replace(changed, original)
        digest = hashlib.sha256(source.encode()).hexdigest()
        assert digest == PUBLICATION_BASE_SHA256
    if digest in (UNWIND_OWNER_SHA256, FILE_OWNER_SHA256, FUNCTION_MAP_OWNER_SHA256):
        source = without_unwind_section(source)
        digest = hashlib.sha256(source.encode()).hexdigest()
    if digest == BASE_OWNER_SHA256:
        return source
    assert digest == OWNER_SHA256
    for changed, original in reversed(OWNER_REVERSE_EDITS):
        assert source.count(changed) == 1
        source = source.replace(changed, original)
    assert hashlib.sha256(source.encode()).hexdigest() == BASE_OWNER_SHA256
    return source

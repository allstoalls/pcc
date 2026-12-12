"""Exact 81a032913 ELF owner inverse before older source-proof layers.

The eleven replacement hunks are the complete elf_x86_64.py delta in
81a032913bc53d23cf42c2a11374101606d293a9, whose parent is
e9373828b880cd0b42b8e8eea48bea4e17c22192. Authenticate both complete
LF owners before handing the restored source to the function-map layer.
This module imports no production code.
"""

import hashlib


OWNER_SHA256 = "a403e949c9c705922f7d827283304671be3dcb67a5eba821715ff49724384dbc"
BASE_OWNER_SHA256 = "4a1bcf676875128a38c2148dbacc757b7e520996e0deb3cb04f9161226b8a91a"
OWNER_REVERSE_EDITS = (
    (
        "from .precise_stackmap import (\n"
        "    ARCH_X86_64,\n"
        "    ARCH_AARCH64,\n"
        "    PRECISE_STACKMAP_TABLE_SYMBOL,\n"
        "    merge_stack_map_payloads,\n"
        "    PreciseStackMapError,\n"
        "    _FUNCTION as _STACK_MAP_FUNCTION,\n"
        "    function_address_offsets,\n",
        "from .precise_stackmap import (\n"
        "    ARCH_X86_64,\n"
        "    ARCH_AARCH64,\n"
        "    PreciseStackMapError,\n"
        "    _FUNCTION as _STACK_MAP_FUNCTION,\n"
        "    function_address_offsets,\n",
    ),
    (
        "        return False\n"
        "\n"
        "\n"
        "def _plan_published_stackmaps(objects):\n"
        "    \"\"\"Bind the merged wire table to exact source-object function targets.\n"
        "\n"
        "    Raw per-object stack-map sections are not copied into a publishing\n"
        "    executable.  The final address offsets belong only to the merged table.\n"
        "    Local function symbols retain their source object identity.\n"
        "    \"\"\"\n"
        "    payloads = []\n"
        "    bindings = {}\n"
        "    for object_index, obj in enumerate(objects):\n"
        "        for section in obj.sections:\n"
        "            if section.name != \".pcc_stackmaps\":\n"
        "                continue\n"
        "            payload = section.data\n"
        "            payloads.append(payload)\n"
        "            offsets = set(function_address_offsets(payload))\n"
        "            for relocation in section.relocations:\n"
        "                if relocation.offset not in offsets:\n"
        "                    raise ElfError(\"unexpected stack-map publication relocation\")\n"
        "                identity = _STACK_MAP_FUNCTION.unpack_from(payload, relocation.offset - 8)[0]\n"
        "                if identity in bindings:\n"
        "                    raise ElfError(\"duplicate published stack-map function id\")\n"
        "                symbol = obj.symbols[relocation.symbol_index]\n"
        "                if identity != function_id(symbol.name):\n"
        "                    raise ElfError(\"published stack-map function identity differs\")\n"
        "                bindings[identity] = (object_index, relocation.symbol_index)\n"
        "    if not payloads or not bindings:\n"
        "        raise ElfError(\"published precise stack-map table has no input maps\")\n"
        "    try:\n"
        "        merged, addresses = merge_stack_map_payloads(tuple(payloads))\n"
        "    except PreciseStackMapError as exc:\n"
        "        raise ElfError(\"merged ELF stack-map table is invalid: \" + str(exc)) from exc\n"
        "    if len(addresses) != len(bindings) or {identity for identity, _ in addresses} != set(bindings):\n"
        "        raise ElfError(\"published stack-map address coverage differs\")\n"
        "    return merged, tuple((offset, bindings[identity][0], bindings[identity][1])\n"
        "                         for identity, offset in addresses)\n"
        "\n"
        "\n"
        "def _link_static_executable_image(\n"
        "    objects: list[ElfObject],\n"
        "    *,\n",
        "        return False\n"
        "\n"
        "\n"
        "def _link_static_executable_image(\n"
        "    objects: list[ElfObject],\n"
        "    *,\n",
    ),
    (
        "        # that never reference this reserved anchor remain byte-identical.\n"
        "        objects.append(host_export_object((), machine=machine))\n"
        "        definitions, undefined = _global_state(objects)\n"
        "    if PRECISE_STACKMAP_TABLE_SYMBOL in definitions:\n"
        "        raise ElfError(\"reserved precise stack-map table anchor must be linker-owned\")\n"
        "    publish_stackmaps = PRECISE_STACKMAP_TABLE_SYMBOL in undefined\n"
        "    published_payload = b\"\"\n"
        "    published_bindings = ()\n"
        "    if publish_stackmaps:\n"
        "        published_payload, published_bindings = _plan_published_stackmaps(objects)\n"
        "        objects.append(ElfObject((), (\n"
        "            ElfSymbol.null(),\n"
        "            ElfSymbol(PRECISE_STACKMAP_TABLE_SYMBOL, SHN_ABS, 0, 0, STB_GLOBAL, STT_NOTYPE),\n"
        "        ), machine))\n"
        "        definitions, undefined = _global_state(objects)\n"
        "    if undefined:\n"
        "        raise ElfError(\"undefined static ELF symbols: \" + \", \".join(sorted(undefined)))\n"
        "    if export_symbols:\n",
        "        # that never reference this reserved anchor remain byte-identical.\n"
        "        objects.append(host_export_object((), machine=machine))\n"
        "        definitions, undefined = _global_state(objects)\n"
        "    if undefined:\n"
        "        raise ElfError(\"undefined static ELF symbols: \" + \", \".join(sorted(undefined)))\n"
        "    if export_symbols:\n",
    ),
    (
        "    alloc_sections: list[tuple[int, int, ElfSection]] = []\n"
        "    for object_index, obj in enumerate(objects):\n"
        "        for section_index, section in enumerate(obj.sections, start=1):\n"
        "            if publish_stackmaps and section.name == \".pcc_stackmaps\":\n"
        "                continue\n"
        "            if not section.flags & SHF_ALLOC:\n"
        "                if section.relocations:\n"
        "                    raise ElfError(f\"non-alloc section {section.name!r} carries relocations\")\n",
        "    alloc_sections: list[tuple[int, int, ElfSection]] = []\n"
        "    for object_index, obj in enumerate(objects):\n"
        "        for section_index, section in enumerate(obj.sections, start=1):\n"
        "            if not section.flags & SHF_ALLOC:\n"
        "                if section.relocations:\n"
        "                    raise ElfError(f\"non-alloc section {section.name!r} carries relocations\")\n",
    ),
    (
        "\n"
        "    has_rw = bool(rw_file_sections or tdata_sections or tbss_sections or bss_sections or got_identities)\n"
        "    has_tls = bool(tdata_sections or tbss_sections)\n"
        "    phnum = 1 + int(has_rw) + int(has_tls) + int(bool(metadata_sections or publish_stackmaps))\n"
        "    header_bytes = _ELF_HEADER.size + phnum * _PROGRAM_HEADER.size\n"
        "    placements: dict[tuple[int, int], _Placement] = {}\n"
        "\n",
        "\n"
        "    has_rw = bool(rw_file_sections or tdata_sections or tbss_sections or bss_sections or got_identities)\n"
        "    has_tls = bool(tdata_sections or tbss_sections)\n"
        "    phnum = 1 + int(has_rw) + int(has_tls) + int(bool(metadata_sections))\n"
        "    header_bytes = _ELF_HEADER.size + phnum * _PROGRAM_HEADER.size\n"
        "    placements: dict[tuple[int, int], _Placement] = {}\n"
        "\n",
    ),
    (
        "    metadata_file_start = 0\n"
        "    metadata_file_end = 0\n"
        "    metadata_address_start = 0\n"
        "    if metadata_sections or publish_stackmaps:\n"
        "        # Metadata is read-only and may be much larger than the signed PC-relative\n"
        "        # window. Keep code, constants and writable globals together first.\n"
        "        # File and virtual positions differ when the RW segment ends in BSS.\n"
        "        metadata_align = max(_PAGE, max((item[2].align for item in metadata_sections), default=8))\n"
        "        metadata_file_start = _align(max(rx_file_end, rw_file_end), metadata_align)\n"
        "        metadata_address_start = _align(max(rx_file_end, rw_memory_end), metadata_align)\n"
        "        cursor = metadata_file_start\n",
        "    metadata_file_start = 0\n"
        "    metadata_file_end = 0\n"
        "    metadata_address_start = 0\n"
        "    if metadata_sections:\n"
        "        # Metadata is read-only and may be much larger than the signed PC-relative\n"
        "        # window. Keep code, constants and writable globals together first.\n"
        "        # File and virtual positions differ when the RW segment ends in BSS.\n"
        "        metadata_align = max(_PAGE, max(item[2].align for item in metadata_sections))\n"
        "        metadata_file_start = _align(max(rx_file_end, rw_file_end), metadata_align)\n"
        "        metadata_address_start = _align(max(rx_file_end, rw_memory_end), metadata_align)\n"
        "        cursor = metadata_file_start\n",
    ),
    (
        "            )\n"
        "            cursor += section.size\n"
        "            address_cursor += section.size\n"
        "        if publish_stackmaps:\n"
        "            cursor += len(published_payload)\n"
        "        metadata_file_end = cursor\n"
        "    image_size = max(rx_file_end, rw_file_end, metadata_file_end, header_bytes)\n"
        "    if coordinator_timing is not None:\n",
        "            )\n"
        "            cursor += section.size\n"
        "            address_cursor += section.size\n"
        "        metadata_file_end = cursor\n"
        "    image_size = max(rx_file_end, rw_file_end, metadata_file_end, header_bytes)\n"
        "    if coordinator_timing is not None:\n",
    ),
    (
        "        placement = placements[(object_index, section_index)]\n"
        "        image[placement.file_offset:placement.file_offset + section.size] = section.data\n"
        "\n"
        "    if publish_stackmaps:\n"
        "        image[metadata_file_start:metadata_file_end] = published_payload\n"
        "        published_payload = b\"\"\n"
        "\n"
        "    if veneer_pools:\n"
        "        from .elf_aarch64_relocations import initialize_veneer_pool\n"
        "        for padding_start, padding_end in veneer_padding:\n",
        "        placement = placements[(object_index, section_index)]\n"
        "        image[placement.file_offset:placement.file_offset + section.size] = section.data\n"
        "\n"
        "    if veneer_pools:\n"
        "        from .elf_aarch64_relocations import initialize_veneer_pool\n"
        "        for padding_start, padding_end in veneer_padding:\n",
    ),
    (
        "        coordinator_timing.complete(\"elf_image_allocate_copy\", image_phase_started)\n"
        "        image_phase_started = coordinator_timing.begin(\"elf_image_resolve_relocate\")\n"
        "    boundaries = {}\n"
        "    if publish_stackmaps:\n"
        "        boundaries[PRECISE_STACKMAP_TABLE_SYMBOL] = base_address + metadata_address_start\n"
        "    for family in (\"init\", \"fini\"):\n"
        "        selected = [item for item in alloc_sections if item[2].name.startswith(\".\" + family + \"_array\")]\n"
        "        begin = min((placements[(oi, si)].address for oi, si, sec in selected), default=0)\n",
        "        coordinator_timing.complete(\"elf_image_allocate_copy\", image_phase_started)\n"
        "        image_phase_started = coordinator_timing.begin(\"elf_image_resolve_relocate\")\n"
        "    boundaries = {}\n"
        "    for family in (\"init\", \"fini\"):\n"
        "        selected = [item for item in alloc_sections if item[2].name.startswith(\".\" + family + \"_array\")]\n"
        "        begin = min((placements[(oi, si)].address for oi, si, sec in selected), default=0)\n",
    ),
    (
        "        image_phase_started = coordinator_timing.begin(\"elf_image_finalize\")\n"
        "    if _input_store is not None:\n"
        "        _input_store.clear()\n"
        "    if publish_stackmaps:\n"
        "        for offset, object_index, symbol_index in published_bindings:\n"
        "            address, _symbol = resolve_symbol(object_index, symbol_index)\n"
        "            _write_int(image, metadata_file_start + offset, address, 64, False)\n"
        "        try:\n"
        "            validate_stack_map_payload(\n"
        "                bytes(image[metadata_file_start:metadata_file_end]),\n"
        "                expected_arch=ARCH_AARCH64 if machine == EM_AARCH64 else ARCH_X86_64,\n"
        "                final_image=True,\n"
        "            )\n"
        "        except PreciseStackMapError as exc:\n"
        "            raise ElfError(\"invalid published ELF stack-map table: \" + str(exc)) from exc\n"
        "\n"
        "    # Validate the exact bytes that will become executable metadata after all\n"
        "    # function-address relocations have been applied.  The final ET_EXEC drops\n"
        "    # section headers, so this is the last owned publication boundary at which\n",
        "        image_phase_started = coordinator_timing.begin(\"elf_image_finalize\")\n"
        "    if _input_store is not None:\n"
        "        _input_store.clear()\n"
        "    # Validate the exact bytes that will become executable metadata after all\n"
        "    # function-address relocations have been applied.  The final ET_EXEC drops\n"
        "    # section headers, so this is the last owned publication boundary at which\n",
    ),
    (
        "            base_address + tls_file_start, tls_file_end - tls_file_start,\n"
        "            tls_memory_end - tls_file_start, tls_align,\n"
        "        ))\n"
        "    if metadata_sections or publish_stackmaps:\n"
        "        program_headers.append(_PROGRAM_HEADER.pack(\n"
        "            PT_LOAD, PF_R, metadata_file_start,\n"
        "            base_address + metadata_address_start,\n",
        "            base_address + tls_file_start, tls_file_end - tls_file_start,\n"
        "            tls_memory_end - tls_file_start, tls_align,\n"
        "        ))\n"
        "    if metadata_sections:\n"
        "        program_headers.append(_PROGRAM_HEADER.pack(\n"
        "            PT_LOAD, PF_R, metadata_file_start,\n"
        "            base_address + metadata_address_start,\n",
    ),
)


def without_precise_stackmap_publication(source):
    assert hashlib.sha256(source.encode()).hexdigest() == OWNER_SHA256
    for changed, original in reversed(OWNER_REVERSE_EDITS):
        assert source.count(changed) == 1
        source = source.replace(changed, original)
    assert hashlib.sha256(source.encode()).hexdigest() == BASE_OWNER_SHA256
    return source

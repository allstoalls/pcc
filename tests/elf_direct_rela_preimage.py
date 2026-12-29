"""Undo the staged RELA span before replaying earlier exact link oracles."""
import hashlib

OWNER_SHA256 = '8dc1f2e6ee13062ba969561114311e9bd201deb0e029150976f208c51bd3fdc0'
BASE_SHA256 = 'c336f03fcf7d882466a13b3c42f9c6e118c5ec5ca7022622ee56f27155ae69c3'
GUARD = 'def _staged_direct_packed_relocations_owned(store, obj, section_index, section, relocations) -> bool:\n    """Only exact checked PCO payloads admit an in-loop raw RELA span.\n\n    Public/custom packed records retain their generator and its callback\n    lifetime. A staged PCO already binds the immutable current payload to\n    its exact source SHA, parser-owned object, section and byte range.\n    """\n    from .owned_elf_inputs import ElfInputStore, _InputObject, _InputSection, _InputSource\n    if (_x86_packed_application_rows is not _ORIGINAL_X86_PACKED_APPLICATION_ROWS\n            or type(store) is not ElfInputStore or type(obj) is not _InputObject\n            or type(obj.symbols) is not tuple or type(obj.sections) is not tuple\n            or type(section_index) is not int or not 1 <= section_index <= len(obj.sections)\n            or obj.sections[section_index - 1] is not section\n            or type(section) is not _InputSection or section.store is not store\n            or type(store.sources) is not list or type(section.source_index) is not int\n            or not 0 <= section.source_index < len(store.sources)\n            or store.current_index != section.source_index\n            or type(relocations) is not _PackedElfRelocations\n            or type(relocations.payload) is not bytes or store.current is not relocations.payload\n            or type(relocations.offset) is not int or type(relocations.size) is not int\n            or type(_RELA) is not struct.Struct or _RELA.format != "<QQq" or _RELA.size != 24):\n        return False\n    source = store.sources[section.source_index]\n    return (type(source) is _InputSource and type(source.kind) is str and source.kind == "PCO"\n            and 0 <= relocations.offset <= len(relocations.payload)\n            and 0 <= relocations.size <= len(relocations.payload) - relocations.offset\n            and relocations.size % 24 == 0)\n\n\n'
ROW_SENTINEL = '\n\n_ORIGINAL_X86_PACKED_APPLICATION_ROWS = _x86_packed_application_rows'
CURSOR_SETUP = '            owned_span = _staged_direct_packed_relocations_owned(\n                _input_store, objects[object_index], section_index, section, relocations,\n            ) if _input_store is not None else False\n            packed_payload = None\n            row_iterator = None\n            position = 0\n            end_position = 0\n            if owned_span:\n                packed_payload = relocations.payload\n                position = relocations.offset\n                end_position = position + relocations.size\n                del relocations\n            else:\n                relocation_sources = [relocations]\n                del relocations\n                row_iterator = iter(_x86_packed_application_rows(relocation_sources.pop()))\n                del relocation_sources\n            raw_words = owned_span and _NATIVE_RELA_WORDS and sys.byteorder == "little"\n            try:\n                while True:\n                    if owned_span:\n                        if position >= end_position:\n                            break\n                        # The immutable checked span supplies its exact bytes.\n                        # Decode into scalar locals; avoid yielding a four-item\n                        # managed tuple and resuming a generator for every row.\n                        if raw_words:\n                            cursor = abi_constant("object.bytes.data_offset") + position\n                            relocation_offset = load_i64(packed_payload, cursor)\n                            if relocation_offset < 0:\n                                relocation_offset = relocation_offset + 0x10000000000000000\n                            relocation_type = load_i32(packed_payload, cursor + 8) & 0xFFFFFFFF\n                            symbol_index = load_i32(packed_payload, cursor + 12) & 0xFFFFFFFF\n                            addend = load_i64(packed_payload, cursor + 16)\n                        else:\n                            relocation_offset, info, addend = _RELA.unpack_from(packed_payload, position)\n                            symbol_index, relocation_type = info >> 32, info & 0xFFFFFFFF\n                        position += 24\n                    else:\n                        try:\n                            relocation_offset, symbol_index, relocation_type, addend = next(row_iterator)\n                        except StopIteration:\n                            break\n'
OLD_ITERATION = '            relocation_sources = [relocations]\n            del relocations\n            for relocation_offset, symbol_index, relocation_type, addend in _x86_packed_application_rows(relocation_sources.pop()):\n'
CURSOR_CLEANUP = "            finally:\n                # A failing application must not retain an iterator or packed\n                # input bytes through the coordinator's traceback.\n                del row_iterator\n                del packed_payload\n"
OLD_CLEANUP = '            del relocation_sources\n'


ARCHIVE_OWNER_SHA256 = 'f3c0dc16bddaf0c5a9d5ffecfaed593cf7d540557f3734b4f9a0ce0f34e38e23'
BLOCK_OWNER_SHA256 = '1df728c6ed7b1924df8223912a6bdfc0e4df2f81a4c8782b05d6c4f21b3a9ae2'
BLOCK_CHECK = '        and ptr_is_null(load_ptr(image, abi_constant("object.bytearray.block_offset")))\n'
BLOCK_IMPORT = 'load_i32, load_i64, load_ptr, null, ptr_is_null, store_i32, store_i64,'
ARCHIVE_PARAMETER = '    archives: list[bytes] | tuple[bytes, ...] = (),'
PREVIOUS_ARCHIVE_PARAMETER = '    archives: list[bytes] = (),'


# C library copies for replaced functions, the GNU property note, and sections
# of mergeable constants.
LIBRARY_OWNER_SHA256 = '2ce28751c687ac3665e1328f034a31c54cdd225421757b053a69dd91edeadcc8'
LIBRARY_COPIES = 'def _with_library_copies(members, definitions, entry: str):\n    """Rename the C functions the program defines inside the C library archive."""\n    from .c_library_names import library_copies, replaced_c_functions\n    replaced = replaced_c_functions(definitions)\n    if not replaced or entry in definitions:\n        return members\n    archive_names = set()\n    for member in members:\n        archive_names.update(member.defines)\n    copies = library_copies(replaced, archive_names, entry)\n    if not copies:\n        return members\n    renamed = []\n    for member in members:\n        if not any(name in member.defines or name in member.undefined for name in copies):\n            renamed.append(member)\n            continue\n        obj = member.object\n        symbols = tuple([\n            ElfSymbol(copies[symbol.name], symbol.section_index, symbol.value, symbol.size,\n                      symbol.binding, symbol.type, symbol.visibility)\n            if symbol.binding != STB_LOCAL and symbol.name in copies else symbol\n            for symbol in obj.symbols\n        ])\n        renamed.append(ElfArchiveMember(\n            member.name, type(obj)(obj.sections, symbols, obj.machine),\n            frozenset([copies.get(name, name) for name in member.defines]),\n            frozenset([copies.get(name, name) for name in member.undefined]),\n        ))\n    return tuple(renamed)\n\n\n'
LIBRARY_CALL = '            _with_library_copies(\n                (read_archive(archive_data, compact_relocations=compact_archive_relocations)\n                 if _input_store is None else _input_store.read_archive(archive_index)),\n                definitions, entry),\n'
PREVIOUS_LIBRARY_CALL = '            (read_archive(archive_data, compact_relocations=compact_archive_relocations)\n             if _input_store is None else _input_store.read_archive(archive_index)),\n'
PROPERTY_NOTE = '                if section.name == ".note.gnu.property" and not section.relocations:\n                    # The features a C compiler\'s object supports (CET, BTI).\n                    # The image has one only when every input does, and pcc\'s\n                    # objects state none, so the image states none either.\n                    continue\n'
MERGE_CONSTANTS = 'SHF_MERGE = 0x10\nSHF_STRINGS = 0x20\n'
MERGE_CHECK = '        section_flags = raw[2]\n        if raw[9] and section_flags & SHF_MERGE:\n            # Merging equal constants is optional. This linker keeps them all,\n            # so the section is an ordinary one.\n            section_flags &= ~(SHF_MERGE | SHF_STRINGS)\n        elif raw[9]:\n            raise ElfError(f"section {raw_names[source_index]!r} has unsupported entsize")\n        if raw[6] or raw[7]:\n            raise ElfError(f"section {raw_names[source_index]!r} has unsupported link/info")\n'
PREVIOUS_MERGE_CHECK = '        if raw[6] or raw[7] or raw[9]:\n            raise ElfError(\n                f"section {raw_names[source_index]!r} has unsupported link/info/entsize"\n            )\n'
MERGE_FLAGS = '            type=section_type,\n            flags=section_flags,\n'
PREVIOUS_MERGE_FLAGS = '            type=section_type,\n            flags=raw[2],\n'


# setjmp and longjmp for programs that name them.
DIVISION_OWNER_SHA256 = 'cd28016039ca1208e94350d1c12144ee77f2dfa500d99406b8d9d5c646bd80b5'
DIVISION_CALL = '    if "div" in undefined or "ldiv" in undefined or "lldiv" in undefined or "imaxdiv" in undefined:\n        from .c_library_divisions import division_object\n        objects.append(parse_relocatable(division_object(\n            ("aarch64" if machine == EM_AARCH64 else "x86_64") + "-unknown-linux-gnu")))\n        definitions, undefined = _global_state(objects)\n'
JUMP_OWNER_SHA256 = 'aab150f4d471d9b19e7c6b97b46ca0dd4ea42ddce74c7618a85f6dc93ca8de1e'
JUMP_IMPORT = 'from .linux_jump_intrinsics import JUMP_FUNCTIONS, jump_object\n'
JUMP_CALL = '    if not undefined.isdisjoint(JUMP_FUNCTIONS):\n        # The functions share labels, so a program that has its own version of\n        # one of them must bring all that it uses.\n        objects.append(jump_object(machine == EM_AARCH64))\n        definitions, undefined = _global_state(objects)\n'


def without_divisions(source):
    """Restore the exact owner from before the link supplied div."""
    if DIVISION_CALL not in source:
        return source
    assert hashlib.sha256(source.encode()).hexdigest() == DIVISION_OWNER_SHA256
    source = source.replace(DIVISION_CALL, "")
    assert hashlib.sha256(source.encode()).hexdigest() == JUMP_OWNER_SHA256
    return source


def without_jump_functions(source):
    """Restore the exact owner from before the link supplied setjmp."""
    source = without_divisions(source)
    if JUMP_IMPORT not in source:
        return source
    assert hashlib.sha256(source.encode()).hexdigest() == JUMP_OWNER_SHA256
    assert source.count(JUMP_IMPORT) == source.count(JUMP_CALL) == 1
    source = source.replace(JUMP_IMPORT, "").replace(JUMP_CALL, "")
    assert hashlib.sha256(source.encode()).hexdigest() == LIBRARY_OWNER_SHA256
    return source


def without_library_copies(source):
    """Restore the exact owner from before a program could replace a C function."""
    source = without_jump_functions(source)
    if LIBRARY_COPIES not in source:
        return source
    assert hashlib.sha256(source.encode()).hexdigest() == LIBRARY_OWNER_SHA256
    for snippet in (LIBRARY_COPIES, LIBRARY_CALL, PROPERTY_NOTE, MERGE_CONSTANTS, MERGE_CHECK, MERGE_FLAGS):
        assert source.count(snippet) == 1
    source = source.replace(LIBRARY_COPIES, "").replace(PROPERTY_NOTE, "")
    source = source.replace(LIBRARY_CALL, PREVIOUS_LIBRARY_CALL).replace(MERGE_CONSTANTS, "")
    source = source.replace(MERGE_CHECK, PREVIOUS_MERGE_CHECK).replace(MERGE_FLAGS, PREVIOUS_MERGE_FLAGS)
    assert hashlib.sha256(source.encode()).hexdigest() == BLOCK_OWNER_SHA256
    return source


def without_bytearray_block_check(source):
    """Restore the exact inline-storage owner for historical controls."""
    source = without_library_copies(source)
    if BLOCK_CHECK not in source:
        return source
    assert hashlib.sha256(source.encode()).hexdigest() == BLOCK_OWNER_SHA256
    assert source.count(BLOCK_CHECK) == source.count(BLOCK_IMPORT) == 1
    source = source.replace(BLOCK_CHECK, "")
    source = source.replace(BLOCK_IMPORT, BLOCK_IMPORT.replace("load_ptr, ", ""))
    assert hashlib.sha256(source.encode()).hexdigest() == ARCHIVE_OWNER_SHA256
    return source


def without_archive_sequence_annotations(source):
    """Restore the exact pre-annotation owner before checking the RELA delta."""
    source = without_bytearray_block_check(source)
    if ARCHIVE_PARAMETER not in source:
        return source
    assert hashlib.sha256(source.encode()).hexdigest() == ARCHIVE_OWNER_SHA256
    assert source.count(ARCHIVE_PARAMETER) == 2
    source = source.replace(ARCHIVE_PARAMETER, PREVIOUS_ARCHIVE_PARAMETER)
    assert hashlib.sha256(source.encode()).hexdigest() == OWNER_SHA256
    return source


def without_direct_rela_span(source):
    source = without_archive_sequence_annotations(source)
    if "def _staged_direct_packed_relocations_owned(" not in source:
        return source
    assert hashlib.sha256(source.encode()).hexdigest() == OWNER_SHA256
    for snippet in (GUARD, ROW_SENTINEL, CURSOR_SETUP, CURSOR_CLEANUP):
        assert source.count(snippet) == 1
    source = source.replace(GUARD, "").replace(ROW_SENTINEL, "")
    start = source.index(CURSOR_SETUP)
    body = start + len(CURSOR_SETUP)
    stop = source.index(CURSOR_CLEANUP, body)
    unindented = "".join(line[4:] if line.startswith("    ") else line
                         for line in source[body:stop].splitlines(keepends=True))
    source = (source[:start] + OLD_ITERATION + unindented + OLD_CLEANUP
              + source[stop + len(CURSOR_CLEANUP):])
    assert hashlib.sha256(source.encode()).hexdigest() == BASE_SHA256
    return source

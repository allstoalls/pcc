"""A prelinked runtime gives the ordinary link's image, or declines the link.

The archive here is small but has what the real one has: members whose data
sections need different alignments, thread locals, imports reached by calls,
GOT loads and pointers, and references from the runtime back to the program.
"""

import os
import random
import struct

import pytest

from pcc.backend import macho_archive, macho_exec, macho_prelink as prelink
from pcc.backend.ar_writer import write_archive
from pcc.backend.arm64_asm_driver import assemble_file
from pcc.backend.macho_archive import Member, read_archive, select_members
from pcc.backend.native_object import (
    NativeObject, decode_packed_native_object, encode_native_object,
)
from pcc.frontends.python import pipeline_runtime_prelink as cache
from pcc.frontends.python import pipeline_self_backend_link as link

# A link checks each import against the host's libSystem.
NEEDS_LIBSYSTEM = pytest.mark.pcc_gate(platforms=("darwin",))

SCANNER = macho_archive._RUNTIME_ROOT_SCANNER
STARTUP = macho_archive.RUNTIME_MAIN_ENTRY

PRINT = """
.section __TEXT,__text,regular,pure_instructions
.p2align 2
.globl _rt_print
_rt_print:
  stp x29, x30, [sp, #-16]!
  adrp x8, _rt_count@PAGE
  ldr x9, [x8, _rt_count@PAGEOFF]
  adrp x10, ___stderrp@GOTPAGE
  ldr x10, [x10, ___stderrp@GOTPAGEOFF]
  adrp x11, _rt_table@GOTPAGE
  ldr x11, [x11, _rt_table@GOTPAGEOFF]
  bl _strlen
  bl rt_local
  bl _rt_helper
  ldp x29, x30, [sp], #16
  ret
rt_local:
  ret
.section __DATA,__const
.p2align 0
_rt_name:
  .byte 111
  .byte 100
  .byte 0
.section __DATA,__data
.p2align 7
.globl _rt_count
_rt_count:
  .quad 5
.p2align 3
.globl _rt_table
_rt_table:
  .quad _rt_print
  .quad _strlen
  .quad _rt_name
"""

HELPER = """
.section __TEXT,__text,regular,pure_instructions
.p2align 2
.globl _rt_helper
_rt_helper:
  adrp x0, _rt_words@PAGE
  add x0, x0, _rt_words@PAGEOFF
  adrp x1, _program_table@GOTPAGE
  ldr x1, [x1, _program_table@GOTPAGEOFF]
  b _free
.section __DATA,__const
.p2align 3
_rt_words:
  .quad _rt_helper
  .quad _program_hook
.section __DATA,__data
.p2align 0
_rt_byte:
  .byte 7
"""

SCAN = f"""
.section __TEXT,__text,regular,pure_instructions
.p2align 2
.globl {SCANNER}
{SCANNER}:
  ret
"""

START = f"""
.section __TEXT,__text,regular,pure_instructions
.p2align 2
.globl {STARTUP}
{STARTUP}:
  b _main
"""

EXTRA = """
.section __TEXT,__text,regular,pure_instructions
.p2align 2
.globl _rt_extra
_rt_extra:
  b _rt_print
"""


def _assembled(source, weak=()):
    sections, undefined = assemble_file(source)
    return NativeObject.from_sections(sections, undefined=undefined, weak_undefined=tuple(weak))


def _program(const_bytes=0, data_bytes=0, body="", references=("_rt_print",), scan=True):
    calls = "".join(f"  bl {name}\n" for name in references) + (f"  bl {SCANNER}\n" if scan else "")
    source = f"""
.section __TEXT,__text,regular,pure_instructions
.p2align 2
.globl _main
_main:
  stp x29, x30, [sp, #-16]!
{calls}  bl _strlen
  bl program_local
  mov w0, #0
  ldp x29, x30, [sp], #16
  ret
program_local:
  ret
.globl _program_hook
_program_hook:
  ret
.section __DATA,__data
.p2align 3
.globl _program_table
_program_table:
  .quad _rt_count
  .quad _program_hook
  .quad _malloc
"""
    if data_bytes:
        source += "program_tail:\n" + "  .byte 3\n" * data_bytes
    if const_bytes:
        source += ".section __DATA,__const\n.p2align 0\nprogram_const:\n" + "  .byte 9\n" * const_bytes
    return _assembled(source + body)


@pytest.fixture(scope="module")
def archive():
    return write_archive([
        ("extra.o", _assembled(EXTRA).to_macho()),
        ("helper.o", _assembled(HELPER).to_macho()),
        ("start.o", _assembled(START).to_macho()),
        ("print.o", _assembled(PRINT).to_macho()),
        ("scan.o", _assembled(SCAN).to_macho()),
    ])


def _packed(program):
    return decode_packed_native_object(encode_native_object(program))


def _view(program):
    return macho_exec.prepare_executable_object(
        [_packed(program)], _consume_inputs=True, _source_view=True, runtime_main=True,
    )


def _ordinary(program, archive):
    return macho_exec.link_prepared_executable(macho_exec.prepare_executable_object(
        [_packed(program)], archives=[archive], _consume_inputs=True, _source_view=True, runtime_main=True,
    ))


def _prelinked(program, archive):
    members = read_archive(archive)
    index = prelink.decode_archive_index(prelink.encode_archive_index(members))
    view = _view(program)
    selected = index.select(*prelink.program_symbol_state(view))
    blob = prelink.encode_prelinked_runtime([members[position] for position in selected])
    return prelink.link_prelinked_executable(prelink.PrelinkedRuntime(blob), view)


@NEEDS_LIBSYSTEM
@pytest.mark.parametrize("const_bytes", (0, 1, 6, 8, 13))
@pytest.mark.parametrize("data_bytes", (0, 1, 104, 130))
def test_image_matches_the_ordinary_link(archive, const_bytes, data_bytes):
    program = _program(const_bytes, data_bytes)
    assert _prelinked(program, archive) == _ordinary(program, archive)


@NEEDS_LIBSYSTEM
def test_member_sets_and_the_startup_adapter_match(archive):
    for options in ({"scan": False}, {"references": ("_rt_extra",)}, {"references": ("_rt_helper",)}):
        program = _program(3, 5, **options)
        assert _prelinked(program, archive) == _ordinary(program, archive)


THREAD = """
.section __TEXT,__text,regular,pure_instructions
.p2align 2
.globl _rt_thread
_rt_thread:
  adrp x0, _rt_slot@PAGE
  add x0, x0, _rt_slot@PAGEOFF
  ret
.section __DATA,__thread_data,thread_local_regular
.p2align 2
_rt_first$tlv$init:
  .long 1
.p2align 3
_rt_slot$tlv$init:
  .quad 9
.section __DATA,__thread_vars,thread_local_variables
.p2align 3
.globl _rt_slot
_rt_slot:
  .quad __tlv_bootstrap
  .quad 0
  .quad _rt_slot$tlv$init
"""


@NEEDS_LIBSYSTEM
def test_thread_locals_match():
    archive = write_archive([("thread.o", _assembled(THREAD).to_macho()),
                             ("print.o", _assembled(PRINT).to_macho()),
                             ("helper.o", _assembled(HELPER).to_macho()),
                             ("scan.o", _assembled(SCAN).to_macho())])
    program = _program(5, 0, references=("_rt_thread", "_rt_print"))
    assert _prelinked(program, archive) == _ordinary(program, archive)


@pytest.mark.parametrize("body", (
    # Replaces an archive symbol, which changes what the archive provides.
    ".section __TEXT,__text,regular,pure_instructions\n.globl _rt_helper\n_rt_helper:\n  ret\n",
    # Shares a runtime local's name: the ordinary link renames one of them.
    ".section __TEXT,__text,regular,pure_instructions\nrt_local:\n  ret\n",
))
def test_inputs_outside_the_contract_are_declined(archive, body):
    with pytest.raises(prelink.PrelinkUnavailable):
        _prelinked(_program(body=body), archive)


def test_selection_matches_the_archive_reader():
    chance = random.Random(7)
    for _round in range(60):
        count = chance.randrange(1, 12)
        names = [f"_s{position}" for position in range(count)]
        if chance.random() < 0.7:
            names[0] = SCANNER
        if chance.random() < 0.7 and count > 1:
            names[-1] = STARTUP
        members = [
            Member(f"{position}.o", bytes([position]), frozenset({name}),
                   frozenset(chance.sample([*names, "_main", "_libc"], min(2, count))))
            for position, name in enumerate(names)
        ]
        pending = set(chance.sample(names, chance.randrange(count + 1))) | {"_libc"}
        defined = {"_main"} if chance.random() < 0.7 else {"_other"}
        expected = []
        select_members(members, pending, already_defined=defined, selected_members=expected, runtime_main=True)
        index = prelink.decode_archive_index(prelink.encode_archive_index(members))
        assert [members[position] for position in index.select(defined, pending)] == expected


def test_many_names_are_found_like_one():
    names = [f"_n{position * 7919 % 1009}" for position in range(300)] + ["_é", "_n1_tail", "_n"]
    encoded = [name.encode() + b"\0" for name in names]
    starts = [sum(map(len, encoded[:position])) for position in range(len(encoded))]
    table = prelink._NameIndex(b"".join(encoded), prelink._name_rows(encoded, starts, list(range(len(names)))))
    wanted = names[::3] + ["_", "_n1", "_missing", "_é", "zz", "_n1_tai"]
    expected = [names.index(name) if name in names else -1 for name in wanted]
    assert [table.find(name) for name in wanted] == expected
    assert table.find_all(wanted) == expected
    assert table.find_all(wanted[-3:]) == expected[-3:]  # too few to read the table
    assert table.find_all([]) == []


def test_damaged_blobs_are_recognised(archive):
    blob = prelink.encode_prelinked_runtime(read_archive(archive))
    for damaged in (b"", blob[:40], blob[:-1], b"x" + blob[1:], blob + b"\0"):
        with pytest.raises(prelink.DamagedPrelink):
            prelink.PrelinkedRuntime(damaged)


# --- the cache ------------------------------------------------------------------

@pytest.fixture
def stored(archive, tmp_path, monkeypatch):
    path = tmp_path / "runtime.a"
    path.write_bytes(archive)
    directory = tmp_path / "cache"
    monkeypatch.setenv("PCC_RUNTIME_LINK_CACHE_DIR", str(directory))
    monkeypatch.setattr(cache, "_SETTLED_NS", -(10 ** 12))
    source = tmp_path / "program.pco"
    source.write_bytes(encode_native_object(_program(3, 2)))
    return path, directory, [("PCO", str(source))]


def _forbid_archive_reads(monkeypatch):
    def refuse(_archive):
        raise AssertionError("the archive was read again")
    monkeypatch.setattr(macho_archive, "read_archive", refuse)


@NEEDS_LIBSYSTEM
def test_the_second_link_does_not_read_the_archive(archive, stored, monkeypatch):
    path, directory, ordered = stored
    expected = _ordinary(_program(3, 2), archive)
    assert cache.link_with_prelinked_runtime(ordered, str(path)) == expected
    assert len(list(directory.glob("*.prelink"))) == 2 and not list(directory.glob("*.tmp"))
    _forbid_archive_reads(monkeypatch)
    assert cache.link_with_prelinked_runtime(ordered, str(path)) == expected


@NEEDS_LIBSYSTEM
def test_a_damaged_or_missing_file_is_made_again(archive, stored):
    path, directory, ordered = stored
    expected = _ordinary(_program(3, 2), archive)
    cache.link_with_prelinked_runtime(ordered, str(path))
    files = sorted(directory.glob("*.prelink"))
    for file in files:
        whole = file.read_bytes()
        file.write_bytes(whole[:-5])
        assert cache.link_with_prelinked_runtime(ordered, str(path)) == expected
        assert file.read_bytes() == whole
        file.unlink()
        assert cache.link_with_prelinked_runtime(ordered, str(path)) == expected
        assert file.read_bytes() == whole


@NEEDS_LIBSYSTEM
def test_a_new_archive_is_a_new_key(stored):
    path, directory, ordered = stored
    assert cache.link_with_prelinked_runtime(ordered, str(path))
    changed = write_archive([
        ("print.o", _assembled(PRINT.replace(".quad 5", ".quad 6")).to_macho()),
        ("helper.o", _assembled(HELPER).to_macho()), ("scan.o", _assembled(SCAN).to_macho()),
    ])
    path.write_bytes(changed)
    assert cache.link_with_prelinked_runtime(ordered, str(path)) == _ordinary(_program(3, 2), changed)
    assert len(list(directory.glob("*.prelink"))) == 4


def test_an_archive_written_just_now_is_not_recorded(stored, monkeypatch):
    path, directory, ordered = stored
    monkeypatch.setattr(cache, "_SETTLED_NS", 10 ** 12)
    assert cache.link_with_prelinked_runtime(ordered, str(path)) is None
    assert not directory.exists()


@pytest.mark.parametrize("setting", ("0", "off"))
def test_the_cache_can_be_turned_off(stored, monkeypatch, setting):
    path, _directory, ordered = stored
    monkeypatch.setenv("PCC_RUNTIME_LINK_CACHE_DIR", setting)
    assert cache.link_with_prelinked_runtime(ordered, str(path)) is None


def test_an_unusable_directory_leaves_the_ordinary_link(stored, tmp_path, monkeypatch):
    path, _directory, ordered = stored
    blocked = tmp_path / "file"
    blocked.write_text("")
    monkeypatch.setenv("PCC_RUNTIME_LINK_CACHE_DIR", str(blocked / "cache"))
    assert cache.link_with_prelinked_runtime(ordered, str(path)) is None


def test_old_files_are_retired_and_others_kept(tmp_path):
    for position in range(cache._KEPT_FILES + 3):
        file = tmp_path / f"{position:02d}.prelink"
        file.write_bytes(b"x")
        os.utime(file, ns=(position, position))
    (tmp_path / "notes.txt").write_text("mine")
    cache._retire_old_files(str(tmp_path))
    kept = sorted(file.name for file in tmp_path.iterdir())
    assert kept == [f"{position:02d}.prelink" for position in range(3, cache._KEPT_FILES + 3)] + ["notes.txt"]


@NEEDS_LIBSYSTEM
def test_the_pipeline_link_writes_the_same_image(archive, stored, tmp_path, monkeypatch):
    path, directory, ordered = stored
    outputs = []
    for name, setting in (("plain", "off"), ("first", str(directory)), ("second", str(directory))):
        monkeypatch.setenv("PCC_RUNTIME_LINK_CACHE_DIR", setting)
        output = tmp_path / name
        link._owned_macho_link_in_process(
            asm_path=None, pcc_asm_inputs=(), pcc_native_object_inputs=(ordered[0][1],),
            runtime_archive=str(path), extra_link_inputs=(), tmp_out_path=str(output),
            link_profile_path=str(tmp_path / (name + ".json")),
        )
        outputs.append(output.read_bytes())
        assert '"native_object": 1' in (tmp_path / (name + ".json")).read_text()
    assert outputs[0] == outputs[1] == outputs[2] == _ordinary(_program(3, 2), archive)
    assert struct.unpack_from("<I", outputs[0])[0] == 0xFEEDFACF
    assert list(directory.glob("*.prelink"))

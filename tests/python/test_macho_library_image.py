"""A program linked behind a kept library image runs like the ordinary link's.

The two library modules here use every kind of reference pcc's emitter
writes, to each other, to the runtime, to libSystem and to the program, and
the program refers back in the same ways. Each result is a sum in which every
reference has its own share, so a wrong one shows in the exit code.
"""

import hashlib
import os
import random
import struct
import subprocess
import sys
from types import SimpleNamespace

import pytest

from pcc.backend import macho_archive, macho_codesign, macho_exec, macho_library_image as library
from pcc.backend import macho_prelink, macho_spec as spec
from pcc.backend.ar_writer import write_archive
from pcc.backend.arm64_asm_driver import assemble_file
from pcc.backend.macho_archive import read_archive
from pcc.backend.native_object import (
    NativeObject, decode_packed_native_object, encode_native_object,
)
from pcc.frontends.python import pipeline_library_link as cache
from pcc.frontends.python.codegen import library_files
from pcc.frontends.python import pipeline_runtime_prelink
from pcc.frontends.python import pipeline_self_backend_link as link

NEEDS_LIBSYSTEM = pytest.mark.pcc_gate(platforms=("darwin",))
RUNS = pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))

_TEXT = ".section __TEXT,__text,regular,pure_instructions\n.p2align 2\n"
_ENTER = "  stp x29, x30, [sp, #-32]!\n  str x19, [sp, #16]\n"
_LEAVE = "  mov x0, x19\n  ldr x19, [sp, #16]\n  ldp x29, x30, [sp], #32\n  ret\n"
_ADD = "  add x19, x19, x0\n"

# 1 from the other module, 2 from the runtime, 4 from the program by a call,
# 8 by a loaded pointer, 16 by a data pointer; 32 from its own table.
FIRST = _TEXT + ".globl _lib_first\n_lib_first:\n" + _ENTER + """
  mov x19, #0
  bl _lib_second
""" + _ADD + """
  bl _rt_two
""" + _ADD + """
  bl _program_four
""" + _ADD + """
  adrp x8, _program_eight@GOTPAGE
  ldr x8, [x8, _program_eight@GOTPAGEOFF]
  ldr x0, [x8]
""" + _ADD + """
  adrp x8, _lib_table@PAGE
  add x8, x8, _lib_table@PAGEOFF
  ldr x9, [x8]
  ldr x0, [x9]
""" + _ADD + """
  ldr x9, [x8, #8]
  ldr x0, [x9]
""" + _ADD + """
  adrp x0, lib_text@PAGE
  add x0, x0, lib_text@PAGEOFF
  mov w1, #0
  bl _access
  add x0, x0, #1
""" + _ADD + _LEAVE + """
.section __DATA,__const
.p2align 0
lib_text:
  .byte 47
  .byte 0
.section __DATA,__data
.p2align 3
.globl _lib_table
_lib_table:
  .quad _program_sixteen
  .quad lib_own
  .quad _access
lib_own:
  .quad 31
"""

SECOND = _TEXT + """
.globl _lib_second
_lib_second:
  adrp x8, _lib_word@GOTPAGE
  ldr x8, [x8, _lib_word@GOTPAGEOFF]
  ldr x0, [x8]
  ret
.section __DATA,__data
.p2align 3
.globl _lib_word
_lib_word:
  .quad 1
"""

RUNTIME = [
    ("two.o", _TEXT + """
.globl _rt_two
_rt_two:
  adrp x8, _rt_slot@PAGE
  ldr x0, [x8, _rt_slot@PAGEOFF]
  ret
.section __DATA,__data
.p2align 3
_rt_slot:
  .quad 2
"""),
    ("more.o", _TEXT + ".globl _rt_more\n_rt_more:\n" + _ENTER + """
  mov x19, #60
  bl _rt_two
""" + _ADD + """
  bl _lib_second
  add x19, x19, x0
  add x19, x19, x0
""" + _LEAVE),
]

SOURCES = ("/pcc/stdlib/first.py", "/pcc/stdlib/second.py")


def _named(source):
    """A constant that names the module's file, as the emitter writes it."""
    text = "".join(f"  .byte {value}\n" for value in source.encode() + b"\0")
    return ".section __DATA,__const\n.p2align 0\nmodule_file:\n  .byte 0\n" + text


def _assembled(source):
    sections, undefined = assemble_file(source)
    return NativeObject.from_sections(sections, undefined=undefined)


def _packed(source):
    return encode_native_object(_assembled(source))


def _program(four=4, body="", calls=("_lib_first",), more=""):
    return _TEXT + ".globl _main\n_main:\n" + _ENTER + "  mov x19, #0\n" + "".join(
        "  bl " + name + "\n" + _ADD for name in calls
    ) + more + _LEAVE + f"""
.globl _program_four
_program_four:
  mov x0, #{four}
  ret
.section __DATA,__data
.p2align 3
.globl _program_eight
_program_eight:
  .quad 8
.globl _program_sixteen
_program_sixteen:
  .quad 16
""" + body


@pytest.fixture(scope="module")
def modules():
    return [_packed(source + _named("/x" + name)) for source, name in zip((FIRST, SECOND), SOURCES)]


@pytest.fixture(scope="module")
def archive():
    return write_archive([(name, _assembled(source).to_macho()) for name, source in RUNTIME])


def _view(sources):
    return macho_exec.prepare_executable_object(
        [decode_packed_native_object(data) for data in sources],
        _consume_inputs=True, _source_view=True, runtime_main=True,
    )


def _image(modules, archive, members=(0,)):
    rows = read_archive(archive)
    return library.build_library_image(library.read_objects(modules), [rows[number].data for number in members], members)


def _linked(program, modules, archive):
    image = library.LibraryImage(_image(modules, archive))
    return b"".join(library.link_with_library_image(image, _view([_packed(program)])))


def _ordinary(program, modules, archive):
    return macho_exec.link_prepared_executable(macho_exec.prepare_executable_object(
        [decode_packed_native_object(data) for data in [_packed(program), *modules]],
        archives=[archive], _consume_inputs=True, _source_view=True, runtime_main=True,
    ))


def _exit_code(executable, directory):
    path = directory / hashlib.sha256(executable).hexdigest()[:16]
    path.write_bytes(executable)
    path.chmod(0o755)
    return subprocess.run([str(path)], timeout=60).returncode


def _names(executable):
    """Symbol names with whether they are external, defined or weak."""
    # The ordinary link numbers local names that repeat.
    return sorted((symbol["name"].split("$link")[0], symbol["n_type"] & ~spec.N_SECT | (symbol["n_sect"] > 0) << 8, symbol["n_desc"])
                  for symbol in spec.parse_object(executable).symbols())


@RUNS
@pytest.mark.parametrize("four", (4, 5))
def test_every_reference_arrives(modules, archive, tmp_path, four):
    program = _program(four)
    executable = _linked(program, modules, archive)
    assert _exit_code(executable, tmp_path) == 59 + four
    assert _exit_code(_ordinary(program, modules, archive), tmp_path) == 59 + four


@NEEDS_LIBSYSTEM
def test_the_symbols_are_the_ordinary_links(modules, archive):
    program = _program(calls=("_lib_first", "_getpid"))
    assert _names(_linked(program, modules, archive)) == _names(_ordinary(program, modules, archive))


@NEEDS_LIBSYSTEM
def test_the_signature_covers_every_page(modules, archive):
    executable = _linked(_program(), modules, archive)
    found = macho_codesign.parse_signature(executable)
    assert found.dataoff + found.datasize == len(executable)
    assert executable[found.dataoff:] == macho_codesign._build_signature_region(
        executable[:found.dataoff], found.dataoff, identifier=found.identifier,
        exec_seg_base=found.exec_seg_base, exec_seg_limit=found.exec_seg_limit, exec_seg_flags=found.exec_seg_flags,
    )


@RUNS
def test_the_program_brings_its_own_imports(modules, archive, tmp_path):
    # getpid through a new stub; _access through the library's; both by pointer.
    more = """
  bl _getpid
  cmp x0, #0
  cset x0, gt
  add x0, x0, #6
  add x19, x19, x0
  adrp x8, program_table@PAGE
  add x8, x8, program_table@PAGEOFF
  ldr x9, [x8]
  adrp x0, program_text@PAGE
  add x0, x0, program_text@PAGEOFF
  mov w1, #0
  blr x9
  add x0, x0, #2
  add x19, x19, x0
  adrp x8, _access@GOTPAGE
  ldr x9, [x8, _access@GOTPAGEOFF]
  adrp x0, program_text@PAGE
  add x0, x0, program_text@PAGEOFF
  mov w1, #0
  blr x9
  add x0, x0, #2
  add x19, x19, x0
"""
    body = """
program_table:
  .quad _access
  .quad _getpid
.section __DATA,__const
.p2align 0
program_text:
  .byte 47
  .byte 46
  .byte 0
"""
    program = _program(more=more, body=body)
    assert _exit_code(_linked(program, modules, archive), tmp_path) == 63 + 7 + 2 + 2


def test_both_versions_of_each_pass_agree(modules, archive, monkeypatch):
    fast = _image(modules, archive, (0, 1))
    host = sys.implementation
    calls = []

    def patch(*arguments):
        # Only compiled code has the raw words that this shared pass needs.
        calls.append(1)
        with monkeypatch.context() as inner:
            inner.setattr(sys, "implementation", host)
            macho_prelink._apply_text(*arguments)
    monkeypatch.setattr(library, "_apply_text", patch)
    monkeypatch.setattr(sys, "implementation", SimpleNamespace(**(vars(host) | {"name": "pcc"})))
    assert _image(modules, archive, (0, 1)) == fast
    assert len(calls) == 4


def test_both_versions_encode_the_same_chains():
    from pcc.backend.macho_host_library_rows import chain_sites

    chance = random.Random(5)
    for _round in range(20):
        size = 3 * macho_exec.PAGE
        places = sorted(chance.sample(range(0, size - 8, 12), 200))
        places = [place for place in places if place % macho_exec.PAGE <= macho_exec.PAGE - 8]
        values = [chance.choice((-1 - chance.randrange(300), chance.randrange(1 << 27))) for _place in places]
        region = bytearray(size)
        for place in places:
            struct.pack_into("<Q", region, place, chance.randrange(256))
        other = bytearray(region)
        assert chain_sites(region, places, values) == _portable_chains(other, places, values)
        assert region == other


def _portable_chains(region, places, values):
    kept = sys.implementation
    sys.implementation = SimpleNamespace(**(vars(kept) | {"name": "pcc"}))
    try:
        return library._chain_sites(region, places, values)
    finally:
        sys.implementation = kept


def test_a_load_that_is_not_aligned_is_declined(archive):
    source = SECOND + ".p2align 0\n  .byte 1\nodd:\n  .quad 5\n" + _TEXT + """
reads_odd:
  adrp x8, odd@PAGE
  ldr x0, [x8, odd@PAGEOFF]
  ret
"""
    data = _packed(source)
    with pytest.raises(macho_prelink.PrelinkUnavailable):
        _image([data], archive, ())


@NEEDS_LIBSYSTEM
@pytest.mark.parametrize("body", (
    # Replaces a library symbol, which the library's own references keep.
    _TEXT + ".globl _lib_second\n_lib_second:\n  ret\n",
    ".section __DATA,__thread_vars,thread_local_variables\n.p2align 3\nslot:\n  .quad __tlv_bootstrap\n"
    "  .quad 0\n  .quad 0\n",
))
def test_programs_the_image_cannot_carry_are_declined(modules, archive, body):
    with pytest.raises(macho_prelink.PrelinkUnavailable):
        _linked(_program(body=body), modules, archive)


def test_an_object_of_another_shape_is_left_out(modules, archive):
    odd = _packed(_TEXT + ".globl _odd\n_odd:\n  ret\n")
    odd = odd.replace(b"\x06\0\0\0__TEXT\x06\0\0\0__text", b"\x06\0\0\0__TEXT\x06\0\0\0__else")
    image = library.LibraryImage(_image([modules[0], odd, modules[1]], archive))
    assert image.left_out == [1]
    assert image.defines(["_odd", "_lib_second"])[0] < 0 <= image.defines(["_lib_second"])[0]


# --- the cache ------------------------------------------------------------------

@pytest.fixture
def stored(modules, archive, tmp_path, monkeypatch):
    path = tmp_path / "runtime.a"
    path.write_bytes(archive)
    monkeypatch.setenv(cache.DIRECTORY_ENV, str(tmp_path / "cache"))
    monkeypatch.setattr(cache, "_LIBRARY_BYTES", 1)
    monkeypatch.setattr(pipeline_runtime_prelink, "_SETTLED_NS", -(10 ** 12))
    rows = []
    for position, data in enumerate([_packed(_program() + _named("/home/me/program.py")), *modules]):
        source = tmp_path / f"{position}.pco"
        source.write_bytes(data)
        rows.append(("PCO", str(source)))
    return path, tmp_path / "cache", rows


def _link(rows, path):
    pieces = cache.link_with_library(rows, str(path))
    return None if pieces is None else b"".join(pieces)


def _forbid_building(monkeypatch):
    def refuse(*_arguments):
        raise AssertionError("the library was linked again")
    monkeypatch.setattr(library, "build_library_image", refuse)


def test_modules_are_the_librarys_by_their_source(modules):
    assert [cache.library_path(data) for data in modules] == ["/x" + name for name in SOURCES]
    assert cache.library_path(_packed(_program() + _named("/home/me/program.py"))) == ""
    assert cache.source_path(_packed(_program() + _named("/home/me/program.py"))) == "/home/me/program.py"
    assert cache.source_path(_packed(_program())) == ""
    # A module of pcc's library refers to its file; the entry defines the names.
    module = "_use:\n  adrp x0, _" + library_files.SYMBOL + "json@GOTPAGE\n"
    entry = module + _named("/home/me/program.py") + "_" + library_files.PROGRAM_SYMBOL + ":\n  .byte 0\n"
    assert cache.library_path(_packed(_TEXT + module)) == library_files.LIBRARY
    assert cache.library_path(_packed(_TEXT + entry)) == ""


@RUNS
def test_an_edited_program_uses_the_kept_image(stored, tmp_path, monkeypatch):
    path, directory, rows = stored
    first = _link(rows, path)
    assert _exit_code(first, tmp_path) == 63
    assert len(list(directory.glob("*.image"))) == 1 and not list(directory.glob("*.tmp"))
    _forbid_building(monkeypatch)
    assert _link(rows, path) == first
    # Another order of the same library is the same image.
    assert _exit_code(_link([rows[0], rows[2], rows[1]], path), tmp_path) == 63
    (tmp_path / "0.pco").write_bytes(_packed(_program(9) + _named("/home/me/program.py")))
    assert _exit_code(_link(rows, path), tmp_path) == 68


@RUNS
def test_the_program_adds_runtime_members(stored, tmp_path, monkeypatch):
    path, _directory, rows = stored
    _link(rows, path)
    _forbid_building(monkeypatch)

    def refuse(_member):
        raise AssertionError("the index knows the members' symbols")
    monkeypatch.setattr(macho_archive, "_inspect_member", refuse)
    (tmp_path / "0.pco").write_bytes(_packed(_program(calls=("_lib_first", "_rt_more"))))
    assert _exit_code(_link(rows, path), tmp_path) == 63 + 64


@RUNS
def test_an_edited_library_module_is_a_new_image(stored, tmp_path):
    path, directory, rows = stored
    _link(rows, path)
    changed = SECOND.replace(".quad 1", ".quad 3") + _named("/x" + SOURCES[1])
    (tmp_path / "2.pco").write_bytes(_packed(changed))
    assert _exit_code(_link(rows, path), tmp_path) == 65
    assert len(list(directory.glob("*.image"))) == 2


@NEEDS_LIBSYSTEM
def test_a_damaged_image_is_made_again(stored):
    path, directory, rows = stored
    expected = _link(rows, path)
    file, = directory.glob("*.image")
    whole = file.read_bytes()
    middle = len(whole) // 2
    for damaged in (b"", whole[:-5], whole[:middle] + bytes([whole[middle] ^ 1]) + whole[middle + 1:]):
        file.write_bytes(damaged)
        assert _link(rows, path) == expected
        assert file.read_bytes() == whole


@NEEDS_LIBSYSTEM
def test_a_library_no_image_holds_is_tried_once(stored, tmp_path, monkeypatch):
    path, directory, rows = stored
    (tmp_path / "1.pco").write_bytes(_packed(FIRST + _named("/x" + SOURCES[0]) + _TEXT
                                             + ".globl _lib_second\n_lib_second:\n  ret\n"))
    assert _link(rows, path) is None
    assert [file.read_bytes() for file in directory.glob("*.image")] == [cache._REFUSED]
    _forbid_building(monkeypatch)
    assert _link(rows, path) is None


@pytest.mark.parametrize("setting", ("0", "off"))
def test_the_cache_can_be_turned_off(stored, monkeypatch, setting):
    path, directory, rows = stored
    monkeypatch.setenv(cache.DIRECTORY_ENV, setting)
    assert _link(rows, path) is None
    assert not directory.exists()


def test_unusable_directories_take_the_ordinary_link(stored, tmp_path, monkeypatch):
    path, _directory, rows = stored
    blocked = tmp_path / "file"
    blocked.write_text("")
    monkeypatch.setenv(cache.DIRECTORY_ENV, str(blocked / "cache"))
    assert _link(rows, path) is None


# --- the runtime alone ------------------------------------------------------------

# A Python program refers to None, whose member needs another one.
NONE = _TEXT + ".globl _rt_none\n_rt_none:\n" + _ENTER + """
  bl _rt_two
  mov x19, x0
  adrp x8, _py_None@GOTPAGE
  ldr x8, [x8, _py_None@GOTPAGEOFF]
  ldr x0, [x8]
""" + _ADD + _LEAVE + """
.section __DATA,__data
.p2align 3
.globl _py_None
_py_None:
  .quad 100
"""


@pytest.fixture
def python(stored, tmp_path, monkeypatch):
    """Programs with less of a library than has an image of its own."""
    path, directory, rows = stored
    path.write_bytes(write_archive(
        [(name, _assembled(source).to_macho()) for name, source in RUNTIME + [("none.o", NONE)]]))
    monkeypatch.setattr(cache, "_LIBRARY_BYTES", 1 << 20)
    program = _program(calls=("_lib_first", "_rt_none"))
    (tmp_path / "0.pco").write_bytes(_packed(program))
    return path, directory, rows


def _members(path):
    """The runtime members in the only image kept there."""
    file, = path.glob("*.image")
    return library.LibraryImage(library.unsealed(file.read_bytes())).members


@RUNS
def test_programs_share_an_image_of_the_runtime(python, modules, tmp_path, monkeypatch):
    path, directory, rows = python
    first = _link(rows, path)
    assert _exit_code(first, tmp_path) == 63 + 102
    assert _names(first) == _names(_ordinary(
        _program(calls=("_lib_first", "_rt_none")), modules, path.read_bytes()))
    # That of the members None needs: the program's own are linked with it.
    assert _members(directory) == [0, 2]
    _forbid_building(monkeypatch)
    assert _link(rows, path) == first
    (tmp_path / "0.pco").write_bytes(_packed(_program(9, calls=("_rt_none", "_rt_more"))))
    assert _exit_code(_link(rows, path), tmp_path) == 102 + 64
    (tmp_path / "1.pco").write_bytes(_packed(FIRST.replace(".quad 31", ".quad 30") + _named("/x" + SOURCES[0])))
    (tmp_path / "0.pco").write_bytes(_packed(_program(calls=("_lib_first", "_rt_none"))))
    assert _exit_code(_link(rows, path), tmp_path) == 63 + 101


@NEEDS_LIBSYSTEM
def test_other_programs_get_no_more_of_the_runtime(python, tmp_path, monkeypatch):
    path, directory, rows = python
    _forbid_building(monkeypatch)
    (tmp_path / "0.pco").write_bytes(_packed(_program(calls=("_lib_first",))))
    assert _link(rows, path) is None
    assert not list(directory.glob("*.image"))


@NEEDS_LIBSYSTEM
def test_a_large_program_takes_the_ordinary_link(python, monkeypatch):
    path, directory, rows = python
    monkeypatch.setattr(cache, "_PROGRAM_BYTES", 100)
    assert _link(rows, path) is None
    assert not directory.exists()


def test_what_was_used_longest_ago_goes_first(tmp_path, monkeypatch):
    monkeypatch.setattr(cache, "_KEPT_BYTES", 30)
    for position in range(5):
        file = tmp_path / f"{position}.image"
        file.write_bytes(b"x" * 10)
        os.utime(file, (position, position))  # seconds: Windows keeps no single nanoseconds
    leftover = tmp_path / "9.image.123.tmp"
    leftover.write_bytes(b"x" * 10)
    os.utime(leftover, ns=(0, 0))
    (tmp_path / "notes.txt").write_bytes(b"x" * 100)
    cache._keep_newest(str(tmp_path), str(tmp_path / "0.image"))
    assert sorted(file.name for file in tmp_path.iterdir()) == ["0.image", "3.image", "4.image", "notes.txt"]


@RUNS
def test_the_pipeline_writes_the_executable(stored, tmp_path):
    path, _directory, rows = stored
    output = tmp_path / "program"
    link._owned_macho_link_in_process(
        asm_path=None, pcc_asm_inputs=(), pcc_native_object_inputs=[row[1] for row in rows],
        runtime_archive=str(path), extra_link_inputs=(), tmp_out_path=str(output),
        link_profile_path=str(tmp_path / "profile.json"),
    )
    assert output.read_bytes() == _link(rows, path)
    assert subprocess.run([str(output)], timeout=60).returncode == 63
    assert '"native_object": 3' in (tmp_path / "profile.json").read_text()

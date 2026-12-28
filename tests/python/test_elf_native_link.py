"""The linker that reads raw tables produces the general linker's bytes."""

from dataclasses import replace
import hashlib
import importlib
import os
import random
import struct
import subprocess

import pytest

from pcc.backend import elf_native_link as native
from pcc.backend import elf_x86_64 as elf
from pcc.backend import owned_elf_link
from pcc.backend.linux_c_library import c_library_names
from pcc.tools import compiler_identity
from tests.python.elf_native_link_support import Memory
from tests.python.test_elf_x86_64 import _ar_member, _exit_42_object
from tests.python.test_owned_elf_staging import _mapped_object

X86 = "x86_64-unknown-linux-gnu"
ARM = "aarch64-unknown-linux-gnu"
CODE, DATA, CONSTANT, TLS = 6, 3, 2, 3 | elf.SHF_TLS
NULL = elf.ElfSymbol.null()
RELOCATION = elf.ElfRelocation


@pytest.fixture
def memory(monkeypatch):
    memory = Memory()
    memory.install(monkeypatch)
    return memory


def _extra(target):
    from pcc.backend.linux_thread_intrinsics import assembly
    return [owned_elf_link._thread_pointer_object(target),
            owned_elf_link.assemble(assembly(target == ARM), target)]


def _write(tmp_path, objects):
    paths = []
    for index, obj in enumerate(objects):
        path = tmp_path / (str(index) + ".o")
        path.write_bytes(elf.emit_relocatable(obj))
        paths.append(str(path))
    return paths


def _archive(tmp_path, name, objects):
    path = tmp_path / name
    path.write_bytes(b"!<arch>\n" + b"".join(
        _ar_member(str(index) + ".o", elf.emit_relocatable(obj)) for index, obj in enumerate(objects)))
    return path


def _both(memory, target, objects, paths, archives=()):
    """The same image from both linkers, or None when both refuse."""
    payloads = [path.read_bytes() for path in archives]
    try:
        expected = bytes(elf.link_static_executable(objects + _extra(target), archives=payloads))
    except elf.ElfError:
        expected = None
    try:
        image = bytes(native.link_image(
            paths, _extra(target), payloads, entry="_start",
            machine=elf.EM_AARCH64 if target == ARM else elf.EM_X86_64))
    except (native.Unproven, elf.ElfError):
        image = None
    assert memory.blocks == {}
    return image, expected


def _x86_object():
    """GOT slots, a thread-local, both initializer tables, weak and boundary names."""
    names = ("tls_var", "answer", "absent", "__init_array_start", "__fini_array_end", "early", "late")
    return elf.ElfObject(
        (elf.ElfSection(".text", 1, CODE, 16, b"\0" * 64, relocations=(
            RELOCATION(0, 2, elf.R_X86_64_GOTTPOFF, -4),
            RELOCATION(4, 3, elf.R_X86_64_GOTPCREL, -4),
            RELOCATION(8, 4, elf.R_X86_64_GOTPCREL, -4),
            RELOCATION(12, 5, elf.R_X86_64_GOTPCREL, -4),
            RELOCATION(16, 3, 41, -4), RELOCATION(20, 3, 42, -4),
            RELOCATION(24, 2, 23), RELOCATION(28, 3, 2, -4), RELOCATION(32, 1, 4, -4),
            RELOCATION(36, 3, 10), RELOCATION(40, 3, 11), RELOCATION(48, 6, 1))),
         elf.ElfSection(".tdata", 1, TLS, 8, (37).to_bytes(8, "little")),
         elf.ElfSection(".tbss", 8, TLS, 32, mem_size=40),
         elf.ElfSection(".data", 1, DATA, 8, (42).to_bytes(8, "little")),
         elf.ElfSection(".init_array.9", 1, DATA, 8, b"\0" * 8, relocations=(RELOCATION(0, 1, 1),)),
         elf.ElfSection(".init_array", 1, DATA, 8, b"\0" * 8, relocations=(RELOCATION(0, 1, 1, 4),)),
         elf.ElfSection(".fini_array", 1, DATA, 8, b"\0" * 8, relocations=(RELOCATION(0, 1, 1, 8),)),
         elf.ElfSection(".rodata", 1, CONSTANT, 16, b"read only bytes"),
         elf.ElfSection(".bss", 8, DATA, 64, mem_size=100)),
        (NULL, elf.ElfSymbol("_start", 1, 0, 64, 1, 2),
         elf.ElfSymbol(names[0], 2, 0, 8, 1, elf.STT_TLS), elf.ElfSymbol(names[1], 4, 0, 8, 1, 1),
         elf.ElfSymbol(names[2], elf.SHN_UNDEF, 0, 0, elf.STB_WEAK, 0),
         elf.ElfSymbol(names[3], elf.SHN_UNDEF, 0, 0, 1, 0),
         elf.ElfSymbol(names[4], elf.SHN_UNDEF, 0, 0, 1, 0)))


def _arm_words(*words):
    return struct.pack("<" + str(len(words)) + "I", *words)


def _arm_object():
    text = _arm_words(
        0x94000000, 0x14000000,  # bl, b
        0x90000000, 0x91000000,  # adrp, add
        0xF9400000, 0xB9400000, 0x79400000, 0x39400000, 0x3DC00000,  # ldr x, w, h, b, q
        0x90000000, 0xF9400000,  # adrp and ldr of a GOT slot
        0x90000000, 0xF9400000,  # the same for a thread offset
        0x91400000, 0x91000000,  # a local-exec thread offset
        0x10000000, 0, 0, 0, 0, 0xD65F03C0, 0xD65F03C0)
    kinds = ((0, 2, 283), (4, 2, 282), (8, 3, 275), (12, 3, 277), (16, 3, 286), (20, 3, 285),
             (24, 3, 284), (28, 3, 278), (32, 3, 299), (36, 3, 311), (40, 3, 312), (44, 4, 541),
             (48, 4, 542), (52, 4, 549), (56, 4, 551), (60, 1, 274), (64, 3, 257), (72, 3, 261),
             (76, 3, 258))
    return elf.ElfObject(
        (elf.ElfSection(".text", 1, CODE, 8, text, relocations=tuple(
            [RELOCATION(offset, symbol, kind) for offset, symbol, kind in kinds])),
         elf.ElfSection(".data", 1, DATA, 16, b"0123456789abcdef"),
         elf.ElfSection(".tdata", 1, TLS, 8, b"\1" * 8),
         elf.ElfSection(".rodata", 1, CONSTANT, 8, b"constant"),
         elf.ElfSection(".bss", 8, DATA, 16, mem_size=48)),
        (NULL, elf.ElfSymbol("_start", 1, 0, 80, 1, 2), elf.ElfSymbol("callee", 1, 80, 8, 1, 2),
         elf.ElfSymbol("value", 2, 0, 16, 1, 1), elf.ElfSymbol("tls_var", 3, 0, 8, 1, elf.STT_TLS)),
        elf.EM_AARCH64)


@pytest.mark.parametrize("target, build", (
    (X86, _exit_42_object), (X86, _x86_object), (ARM, _arm_object),
), ids=("exit", "x86-64", "aarch64"))
@pytest.mark.parametrize("resident", (0, 1 << 30))
def test_every_relocation_kind(memory, monkeypatch, tmp_path, target, build, resident):
    monkeypatch.setattr(native, "_RESIDENT_BYTES", resident)
    obj = build()
    image, expected = _both(memory, target, [obj], _write(tmp_path, [obj]))
    assert image is not None and image == expected
    if build is not _exit_42_object:
        assert elf.parse_static_executable(image)["tls_segments"] == 1


@pytest.mark.parametrize("bss, veneers", ((1 << 20, False), (1 << 28, True)))
def test_far_branches_go_through_the_same_veneers(memory, tmp_path, bss, veneers):
    # A function symbol past a large zero section is as far away as one past
    # 256 MiB of code, without a file of that size.
    far = elf.ElfObject(
        (elf.ElfSection(".bss", 8, DATA, 16, mem_size=bss + 64),),
        (NULL, elf.ElfSymbol("far", 1, bss, 8, 1, 2), elf.ElfSymbol("farther", 1, bss + 32, 8, 1, 2)),
        elf.EM_AARCH64)
    near = elf.ElfObject(
        (elf.ElfSection(".text", 1, CODE, 4, _arm_words(*[0x94000000] * 4, 0x14000000, 0xD65F03C0),
                        relocations=(RELOCATION(0, 2, 283), RELOCATION(4, 3, 283), RELOCATION(8, 2, 283),
                                     RELOCATION(12, 1, 283), RELOCATION(16, 3, 282))),),
        (NULL, elf.ElfSymbol("_start", 1, 0, 24, 1, 2), elf.ElfSymbol("far", 0, 0, 0, 1, 0),
         elf.ElfSymbol("farther", 0, 0, 0, 1, 0)), elf.EM_AARCH64)
    image, expected = _both(memory, ARM, [near, far], _write(tmp_path, [near, far]))
    assert image is not None and image == expected
    assert (_arm_words(0x58000050, 0xD61F0200) in image) is veneers


def test_archives_select_the_same_members_in_the_same_order(memory, tmp_path):
    def member(name, needs=(), weak=False):
        relocations = tuple([RELOCATION(index * 4, 2 + index, 2, -4) for index in range(len(needs))])
        return elf.ElfObject(
            (elf.ElfSection(".text", 1, CODE, 16, name.encode().rjust(16, b"\x90"), relocations=relocations),),
            (NULL, elf.ElfSymbol(name, 1, 0, 16, elf.STB_WEAK if weak else 1, 2)) + tuple(
                [elf.ElfSymbol(need, 0, 0, 0, 1, 0) for need in needs]))

    start = [member("_start", ("answer", "common"))]
    first = _archive(tmp_path, "first.a", [
        member("helper", ("deep",)), member("unused"), member("answer", ("helper",)), member("common", weak=True)])
    second = _archive(tmp_path, "second.a", [member("common"), member("deep")])
    paths = _write(tmp_path, start)
    image, expected = _both(memory, X86, start, paths, [first, second])
    assert image is not None and image == expected
    assert b"helper" in image and b"unused" not in image
    # Archives are searched once, in the order given.
    assert _both(memory, X86, start, paths, [second, first]) == (None, None)


def test_a_strong_definition_replaces_a_weak_one(memory, tmp_path):
    weak = _x86_object()
    weak = replace(weak, symbols=weak.symbols + (elf.ElfSymbol("extra", 4, 4, 4, elf.STB_WEAK, 1),))
    strong = elf.ElfObject((elf.ElfSection(".data", 1, DATA, 8, b"stronger"),),
                           (NULL, elf.ElfSymbol("extra", 1, 0, 8, 1, 1)))
    user = elf.ElfObject(
        (elf.ElfSection(".data", 1, DATA, 8, b"\0" * 8, relocations=(RELOCATION(0, 1, 1),)),),
        (NULL, elf.ElfSymbol("extra", 0, 0, 0, 1, 0)))
    for objects in ([weak, user], [weak, strong, user], [strong, user, weak]):
        image, expected = _both(memory, X86, objects, _write(tmp_path, objects))
        assert image is not None and image == expected


def _random_objects(rng, arm):
    """Objects whose symbols and relocations are mostly, not always, valid."""
    kinds = ([257, 258, 260, 261, 274, 275, 277, 278, 282, 283, 284, 285, 286, 299, 311, 312, 541, 542, 549, 551]
             if arm else [1, 2, 4, 9, 10, 11, 22, 23, 41, 42])
    count = rng.randint(1, 3)
    shapes = []
    names = []
    for index in range(count):
        sections, symbols = [], [NULL]
        for name, kind, flags in ((".text", 1, CODE), (".data", 1, DATA), (".tdata", 1, TLS),
                                  (".rodata", 1, CONSTANT), (".init_array", 1, DATA), (".bss", 8, DATA),
                                  (".tbss", 8, TLS)):
            if name != ".text" and rng.random() < 0.4:
                continue
            size = 8 * rng.randint(1, 12)
            sections.append((name, kind, flags, 1 << rng.randint(2, 6), size))
        for number, section in enumerate(sections, 1):
            for local in (True, False):
                if rng.random() < 0.3:
                    continue
                name = "s" + str(index) + "_" + str(number) + str(local)
                symbol_type = 6 if section[2] == TLS else 2 if section[0] == ".text" else 1
                binding = 0 if local else rng.choice((1, 1, 1, 2))
                symbols.append(elf.ElfSymbol(name, number, 4 * rng.randint(0, section[4] // 4 - 1), 4, binding,
                                             symbol_type))
                if not local:
                    names.append((name, symbol_type))
        shapes.append((sections, symbols))
    shapes[0][1].append(elf.ElfSymbol("_start", 1, 0, 8, 1, 2))
    objects = []
    for sections, symbols in shapes:
        own = {symbol.name for symbol in symbols}
        for name, symbol_type in names:
            if name not in own and rng.random() < 0.5:
                symbols.append(elf.ElfSymbol(name, 0, 0, 0, rng.choice((1, 1, 2)), symbol_type))
        if rng.random() < 0.2:
            symbols.append(elf.ElfSymbol(rng.choice(("__init_array_start", "missing")), 0, 0, 0,
                                         rng.choice((1, 2)), 0))
        symbols.sort(key=lambda symbol: (symbol.name != "", symbol.binding != 0))
        built = []
        for name, kind, flags, align, size in sections:
            if kind == 8:
                built.append(elf.ElfSection(name, kind, flags, align, mem_size=size))
                continue
            relocations = []
            for offset in range(0, size - 7, 8):
                relocation = rng.choice(kinds)
                fitting = [
                    number for number, symbol in enumerate(symbols)
                    if number and (symbol.type == 6) == (relocation in (22, 23, 541, 542, 549, 551))
                    and (relocation not in (282, 283) or symbol.type == 2)]
                if fitting and rng.random() < 0.7:
                    addend = 0 if arm else rng.choice((0, -4, 8))
                    relocations.append(RELOCATION(offset, rng.choice(fitting), relocation, addend))
            data = b"".join([
                struct.pack("<II", {282: 0x14000000, 283: 0x94000000}.get(row, 0x91000000), 0xD503201F)
                for row in [next((r.type for r in relocations if r.offset == offset), 0)
                            for offset in range(0, size, 8)]])
            built.append(elf.ElfSection(name, kind, flags, align, data, relocations=tuple(relocations)))
        objects.append(elf.ElfObject(tuple(built), tuple(symbols),
                                     elf.EM_AARCH64 if arm else elf.EM_X86_64))
    return objects


@pytest.mark.parametrize("arm", (False, True), ids=("x86-64", "aarch64"))
def test_random_objects_link_the_same_or_are_left_to_the_general_linker(memory, tmp_path, arm):
    linked = 0
    for seed in range(400):
        objects = _random_objects(random.Random(seed), arm)
        try:
            paths = _write(tmp_path, objects)
        except elf.ElfError:
            continue
        image, expected = _both(memory, ARM if arm else X86, objects, paths)
        # An image the general linker refuses must never come out here.
        assert image is None or image == expected, seed
        linked += image is not None
    assert linked >= 100, linked


def test_damaged_tables_never_reach_an_image(memory, tmp_path):
    """Any changed byte gives the general linker's image or no image."""
    obj = _x86_object()
    original = elf.emit_relocatable(obj)
    path = tmp_path / "damaged.o"
    rng = random.Random(7)
    refused = 0
    for _ in range(3000):
        data = bytearray(original)
        position = rng.randrange(len(data))
        data[position] = rng.choice((0, 1, 0x7F, 0x80, 0xFF, data[position] ^ (1 << rng.randrange(8))))
        path.write_bytes(data)
        try:
            image = bytes(native.link_image([str(path)], _extra(X86), [], entry="_start", machine=62))
        except (native.Unproven, elf.ElfError):
            refused += 1
            assert memory.blocks == {}
            continue
        assert memory.blocks == {}
        expected = bytes(elf.link_static_executable([elf.parse_relocatable(bytes(data))] + _extra(X86)))
        assert image == expected, (position, original[position], data[position])
    assert refused > 100
    for size in (0, 63, 64, len(original) // 2, len(original) - 1):
        path.write_bytes(original[:size])
        with pytest.raises(native.Unproven):
            native.link_image([str(path)], _extra(X86), [], entry="_start", machine=62)


def test_an_input_that_changes_between_the_passes_is_refused(memory, monkeypatch, tmp_path):
    monkeypatch.setattr(native, "_RESIDENT_BYTES", 0)
    obj = _exit_42_object()
    path = _write(tmp_path, [obj])[0]
    layout = native._Layout

    def change(*args):
        with open(path, "ab") as stream:
            stream.write(b"more")
        return layout(*args)

    monkeypatch.setattr(native, "_Layout", change)
    with pytest.raises(native.Unproven, match="changed"):
        native.link_image([path], _extra(X86), [], entry="_start", machine=62)


def test_the_driver_uses_it_and_falls_back(memory, monkeypatch, tmp_path):
    used = []
    link_image = native.link_image

    def observed(*args, **kwargs):
        image = link_image(*args, **kwargs)
        used.append(len(image))
        return image

    monkeypatch.setattr(native, "link_image", observed)
    output = tmp_path / "program"

    def link(obj, **options):
        used.clear()
        owned_elf_link.link_inputs(
            target=X86, output=str(output), objects=_write(tmp_path, [obj]), **options)
        return output.read_bytes()

    fast = link(_x86_object())
    assert used and fast == bytes(elf.link_static_executable([_x86_object()] + _extra(X86)))
    # The stack maps of a precise collector stay with the general linker.
    assert link(_mapped_object()) == bytes(elf.link_static_executable([_mapped_object()] + _extra(X86)))
    assert not used
    # So does a request for a link map.
    link(_x86_object(), map_path=str(tmp_path / "map"))
    assert not used and (tmp_path / "map").exists()
    # And every diagnostic.
    broken = replace(_exit_42_object(), symbols=_exit_42_object().symbols + (
        elf.ElfSymbol("missing", 0, 0, 0, 1, 0),))
    output.unlink()
    with pytest.raises(elf.ElfError, match="undefined static ELF symbols: missing"):
        link(broken)
    assert not used and not output.exists()


def test_one_assembly_input_does_not_take_the_whole_program_to_the_general_linker(memory, monkeypatch, tmp_path):
    """A module too large to be packed in its worker arrives as text among many objects."""
    images = []
    link_image = native.link_image
    monkeypatch.setattr(native, "link_image", lambda *args, **options: (
        images.append(link_image(*args, **options)), images[-1])[1])
    text = tmp_path / "large.s"
    text.write_bytes(b".intel_syntax noprefix\r\n.text\r\n.globl large\r\nlarge:\r\n mov eax, 42\r\n ret\r\n"
                     b".globl calls\r\ncalls:\r\n call _start\r\n ret\r\n")
    first, last = _write(tmp_path, [_exit_42_object(), elf.ElfObject(
        (elf.ElfSection(".text", 1, CODE, 16, b"\0" * 16, relocations=(
            RELOCATION(0, 2, 2, -4), RELOCATION(8, 3, 1))),),
        (NULL, elf.ElfSymbol("last", 1, 0, 16, 1, 2), elf.ElfSymbol("large", 0, 0, 0, 1, 0),
         elf.ElfSymbol("calls", 0, 0, 0, 1, 0)))])
    manifest = tmp_path / "inputs"
    manifest.write_text("pcc.macho-internal-inputs.v1\n3\nPCO\t%s\nASM\t%s\nPCO\t%s\n" % (first, text, last))
    programs = []
    for options in ({}, {"map_path": str(tmp_path / "map")}):  # a link map asks for the general linker
        output = tmp_path / "program"
        owned_elf_link.link_inputs(target=X86, output=str(output), manifest=str(manifest), **options)
        programs.append(output.read_bytes())
    assert len(images) == 1 and programs[0] == bytes(images[0]) and programs[0] == programs[1]


@pytest.mark.parametrize("target", (X86, ARM))
def test_both_linkers_publish_the_c_library_for_dlopen(memory, tmp_path, target):
    """A program that opens libraries offers them its C library; another program does not."""
    machine = elf.EM_AARCH64 if target == ARM else elf.EM_X86_64
    names = c_library_names(machine)

    def code(symbols):
        return elf.ElfObject((elf.ElfSection(".text", 1, CODE, 16, bytes(16)),), (NULL, *symbols), machine)

    library = code([elf.ElfSymbol(name, 1, 0, 16, 1, 2) for name in names])
    archive = _archive(tmp_path, "runtime.a", [library])
    images = []
    for needed in ("dlopen", "malloc"):
        start = code([elf.ElfSymbol("_start", 1, 0, 16, 1, 2), elf.ElfSymbol(needed, 0, 0, 0, 1, 0)])
        for options in ({}, {"map_path": str(tmp_path / "map")}):  # a link map asks for the general linker
            output = tmp_path / "program"
            owned_elf_link.link_inputs(target=target, output=str(output), objects=_write(tmp_path, [start]),
                                       archives=[str(archive)], **options)
            images.append(output.read_bytes())
    assert images[0] == images[1] and images[2] == images[3]
    table = images[0].index(b"PCCEXP01")
    assert struct.unpack_from("<Q", images[0], table + 8) == (len(names),)
    assert b"PCCEXP01" not in images[2]


def test_an_archive_other_than_the_verified_one_is_refused(memory, tmp_path):
    archive = _archive(tmp_path, "library.a", [])
    options = dict(target=X86, output=str(tmp_path / "program"), archives=[str(archive)],
                   objects=_write(tmp_path, [_exit_42_object()]))
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    owned_elf_link.link_inputs(**options, expected_archive_identity=(str(archive), digest))
    with pytest.raises(elf.ElfError, match="archive identity changed"):
        owned_elf_link.link_inputs(**options, expected_archive_identity=(str(archive), "0" * 64))


def test_a_large_image_carries_its_own_identity(monkeypatch, tmp_path):
    monkeypatch.setattr(owned_elf_link, "image_seal",
                        lambda image: compiler_identity.image_seal(image, minimum=1))
    paths = _write(tmp_path, [_exit_42_object()])
    output = tmp_path / "program"
    owned_elf_link.link_inputs(target=X86, output=str(output), objects=paths)
    sealed = output.read_bytes()
    image = bytes(elf.link_static_executable([_exit_42_object()] + _extra(X86)))
    seal = compiler_identity.image_seal(image, minimum=1)
    assert sealed == image + seal and seal.endswith(hashlib.sha256(image).digest())
    elf.parse_static_executable(sealed)
    # The identity follows the image, without reading all of it.
    identity = compiler_identity.native_executable_identity(str(output))
    prefix = b"pcc.running-compiler.v1\0"
    assert identity == hashlib.sha256(prefix + seal).hexdigest()
    changed = image[:-1] + bytes((image[-1] ^ 1,))
    output.write_bytes(changed + compiler_identity.image_seal(changed, minimum=1))
    assert compiler_identity.native_executable_identity(str(output)) != identity
    # A small image has no seal, and its identity is that of its bytes.
    assert compiler_identity.image_seal(image) == b""
    output.write_bytes(image)
    assert compiler_identity.native_executable_identity(str(output)) == hashlib.sha256(prefix + image).hexdigest()


_PROGRAM = '''
import sys
from pcc.backend import elf_native_link as native


def main():
    with open(sys.argv[2], "rb") as stream:
        archive = stream.read()
    assert native.available()
    image = native.link_image(sys.argv[4:], [], [archive], entry="_start", machine=int(sys.argv[3]))
    with open(sys.argv[1], "wb") as stream:
        stream.write(bytes(image))


main()
'''


@pytest.mark.integration
def test_compiled_linker_matches_the_general_linker(tmp_path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python_multi

    source, program = tmp_path / "linker.py", tmp_path / "linker"
    source.write_text(_PROGRAM, encoding="utf-8")
    modules = ["pcc.backend"] + ["pcc.backend." + name for name in (
        "elf_native_link", "elf_x86_64", "elf_aarch64_relocations", "elf_host_exports", "precise_stackmap")]
    compile_python_multi(
        [importlib.import_module(name).__file__ for name in modules] + [str(source)], str(program),
        module_names=modules + ["linker"], entry_module="linker", recursive_stdlib=True, backend="self",
        runtime_archive=str(pcc_runtime_archive))
    archive = _archive(tmp_path, "empty.a", [])
    for target, machine, build in ((X86, 62, _x86_object), (ARM, 183, _arm_object)):
        objects = [build()] + _extra(target)
        output = tmp_path / ("image" + str(machine))
        result = subprocess.run(
            [str(program), str(output), str(archive), str(machine)] + _write(tmp_path, objects),
            capture_output=True, text=True, timeout=60, env=dict(os.environ, PCC_HOST_PYTHON="/nonexistent"))
        assert (result.returncode, result.stderr) == (0, "")
        assert output.read_bytes() == bytes(elf.link_static_executable(objects))

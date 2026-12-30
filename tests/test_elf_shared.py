"""The owned ET_DYN writer: tables, name binding and what it refuses.

Loading is checked elsewhere; these tests read the image of either machine
back with a small reader of the gABI tables.
"""

import ast
import os
import struct
from pathlib import Path

import pytest

from pcc.backend import elf_shared, elf_x86_64 as elf
from pcc.backend.elf_shared import link_shared_library
from pcc.backend.linux_c_library import c_library_names, exports_for_libraries
from pcc.backend.owned_object_emit import assemble_position_independent

ROOT = Path(__file__).resolve().parents[1]
X86 = "x86_64-unknown-linux-gnu"
ARM = "aarch64-unknown-linux-gnu"
BOTH = pytest.mark.parametrize("target", (X86, ARM))

SOURCE = """
    typedef unsigned long size_t;
    extern void *malloc(size_t);
    extern size_t strlen(const char *);
    int value = 4;
    static int inner = 7;
    const char *const names[] = {"zero", "one"};
    void *(*allocate)(size_t) = malloc;
    int add(int a, int b) { return a + b; }
    int length(const char *text) { return (int)strlen(text) + inner; }
    const char *name(int index) { return names[index]; }
    static int order;
    __attribute__((constructor)) static void start(void) { order = 5; }
    __attribute__((destructor)) static void stop(void) { order = 0; }
    int started(void) { return order; }
"""
# The C frontend registers a destructor with atexit.
IMPORTS = ("atexit", "malloc", "strlen")


def _object(source, target):
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator, TranslationUnit, _artifact_to_compiled_unit

    evaluator = CEvaluator(backend="self", target_triple=target)
    artifacts = evaluator._compile_translation_units(
        [TranslationUnit(name="unit.c", path="unit.c", source=source)], str(ROOT), False, 1, frontend_opt_level=0)
    return assemble_position_independent(_artifact_to_compiled_unit(artifacts[0])[1], target)


class _Image:
    def __init__(self, data):
        self.data = data
        self.header = elf._ELF_HEADER.unpack_from(data, 0)
        self.segments = [elf._PROGRAM_HEADER.unpack_from(data, self.header[5] + 56 * index)
                         for index in range(self.header[10])]
        start, size = next((row[2], row[5]) for row in self.segments if row[0] == elf_shared.PT_DYNAMIC)
        self.dynamic = {}
        for tag, value in struct.iter_unpack("<QQ", data[start:start + size]):
            if tag == elf_shared.DT_NULL:
                break
            assert tag not in self.dynamic
            self.dynamic[tag] = value
        self.buckets, count = struct.unpack_from("<2I", data, self.dynamic[elf_shared.DT_HASH])
        rows = [elf._SYMBOL.unpack_from(data, self.dynamic[elf_shared.DT_SYMTAB] + 24 * index)
                for index in range(count)]
        strings = self.dynamic[elf_shared.DT_STRTAB]
        self.names = [data[strings + row[0]:data.index(b"\0", strings + row[0])].decode() for row in rows]
        self.symbols = dict(zip(self.names, rows))
        table = self.dynamic.get(elf_shared.DT_RELA, 0)
        self.relocations = list(struct.iter_unpack(
            "<QQq", data[table:table + self.dynamic.get(elf_shared.DT_RELASZ, 0)]))

    def segment(self, address):
        return next(row for row in self.segments if row[0] == elf.PT_LOAD and row[3] <= address < row[3] + row[6])

    def find(self, name):
        """The symbol index that a loader finds through DT_HASH, or 0."""
        base = self.dynamic[elf_shared.DT_HASH] + 8
        current = struct.unpack_from("<I", self.data, base + elf_shared.symbol_hash(name.encode()) % self.buckets * 4)[0]
        while current and self.names[current] != name:
            current = struct.unpack_from("<I", self.data, base + (self.buckets + current) * 4)[0]
        return current


def test_symbol_hash_is_the_gabi_function():
    assert elf_shared.symbol_hash(b"") == 0
    assert elf_shared.symbol_hash(b"printf") == 0x077905A6
    assert elf_shared.symbol_hash(b"a_name_that_overflows_twenty_eight_bits") < 1 << 28


@BOTH
def test_image_has_the_tables_a_loader_needs(target):
    image = _Image(link_shared_library([_object(SOURCE, target)], host_import_symbols=IMPORTS))
    assert image.header[1] == elf_shared.ET_DYN
    assert image.header[2] == (elf.EM_X86_64 if target == X86 else elf.EM_AARCH64)
    assert not any(row[1] & elf.PF_W and row[1] & elf.PF_X for row in image.segments)
    assert next(row for row in image.segments if row[0] == elf_shared.PT_GNU_STACK)[1] & elf.PF_X == 0
    assert 1 not in image.dynamic  # DT_NEEDED
    imports = [name for name, row in image.symbols.items() if name and row[3] == 0]
    assert sorted(imports) == list(IMPORTS)
    exports = {name for name, row in image.symbols.items() if row[3]}
    assert exports == {"value", "names", "allocate", "add", "length", "name", "started"}
    for name in imports + sorted(exports):
        assert image.names[image.find(name)] == name
    assert image.find("inner") == image.find("nothing") == 0
    assert image.segment(image.symbols["add"][4])[1] == elf.PF_R | elf.PF_X
    assert image.segment(image.symbols["value"][4])[1] == elf.PF_R | elf.PF_W
    assert image.dynamic[elf_shared.DT_INIT_ARRAYSZ] == 16 and elf_shared.DT_FINI_ARRAY not in image.dynamic


@BOTH
def test_every_dynamic_relocation_completes_one_writable_word(target):
    image = _Image(link_shared_library([_object(SOURCE, target)], host_import_symbols=IMPORTS))
    relative, slot, absolute = (8, 6, 1) if target == X86 else (1027, 1025, 257)
    places = [row[0] for row in image.relocations]
    assert places == sorted(set(places)) and all(place % 8 == 0 for place in places)
    # The code may refer to an import through its slot only.
    assert {row[1] & 0xFFFFFFFF for row in image.relocations} == {relative, slot, absolute}
    for place, info, addend in image.relocations:
        assert image.segment(place)[1] & elf.PF_W
        if info & 0xFFFFFFFF == relative:
            assert info >> 32 == 0 and image.segment(addend)
        else:
            assert image.names[info >> 32] in IMPORTS and addend == 0
    allocate = image.symbols["allocate"][4]
    assert [(info >> 32, info & 0xFFFFFFFF) for place, info, _ in image.relocations if place == allocate] == [
        (image.names.index("malloc"), absolute)]


@BOTH
def test_constants_with_addresses_become_read_only_after_loading(target):
    """A constant pointer table is written once, so it lies in PT_GNU_RELRO."""
    pointers = elf.ElfSection(".rodata.pointers", elf.SHT_PROGBITS, elf.SHF_ALLOC, 8, bytes(8), relocations=(
        elf.ElfRelocation(0, 1, elf.R_X86_64_64 if target == X86 else 257, 0),))
    obj = elf.ElfObject((pointers,), (elf.ElfSymbol.null(), elf.ElfSymbol(
        "pointers", 1, 0, 8, elf.STB_GLOBAL, elf.STT_OBJECT)), elf.EM_X86_64 if target == X86 else elf.EM_AARCH64)
    image = _Image(link_shared_library([obj]))
    sealed = next(row for row in image.segments if row[0] == elf_shared.PT_GNU_RELRO)
    address = image.symbols["pointers"][4]
    assert sealed[3] <= address < sealed[3] + sealed[6]
    assert sealed[3] % 4096 == (sealed[3] + sealed[6]) % 4096 == 0
    assert [(row[0], row[2]) for row in image.relocations] == [(address, address)]


@BOTH
def test_constructor_tables_keep_their_priority_order(target):
    machine = elf.EM_X86_64 if target == X86 else elf.EM_AARCH64
    code = elf.ElfSection(".text", elf.SHT_PROGBITS, elf.SHF_ALLOC | elf.SHF_EXECINSTR, 16, bytes(32))
    tables = [elf.ElfSection(name, elf.SHT_PROGBITS, elf.SHF_ALLOC | elf.SHF_WRITE, 8, bytes(8), relocations=(
        elf.ElfRelocation(0, 1, elf.R_X86_64_64 if target == X86 else 257, addend),))
        for name, addend in ((".init_array.0000000200", 8), (".fini_array.0000000200", 24),
                             (".init_array.0000000100", 0), (".fini_array.0000000100", 16))]
    obj = elf.ElfObject((code, *tables), (elf.ElfSymbol.null(), elf.ElfSymbol(
        "run", 1, 0, 32, elf.STB_GLOBAL, elf.STT_FUNC)), machine)
    image = _Image(link_shared_library([obj]))
    run = image.symbols["run"][4]
    values = {place: addend - run for place, _info, addend in image.relocations}
    for table, size, expected in ((elf_shared.DT_INIT_ARRAY, elf_shared.DT_INIT_ARRAYSZ, [0, 8]),
                                  (elf_shared.DT_FINI_ARRAY, elf_shared.DT_FINI_ARRAYSZ, [16, 24])):
        start = image.dynamic[table]
        assert [values[start + offset] for offset in range(0, image.dynamic[size], 8)] == expected


@BOTH
def test_named_exports_keep_other_definitions_inside(target):
    objects = [_object("int helper(int n){return n+1;}", target),
               _object("int helper(int n); int entry(void){return helper(41);}", target)]
    assert set(_Image(link_shared_library(objects)).names) == {"", "helper", "entry"}
    assert set(_Image(link_shared_library(objects, export_symbols=("entry",))).names) == {"", "entry"}
    with pytest.raises(elf.ElfError, match="does not define its export: absent"):
        link_shared_library(objects, export_symbols=("absent",))
    private = _Image(link_shared_library([_object("static int value=4;", target)]))
    assert private.names == [""]


@BOTH
def test_zeroed_memory_takes_no_file_space(target):
    machine = elf.EM_X86_64 if target == X86 else elf.EM_AARCH64
    zeros = elf.ElfSection(".bss", elf.SHT_NOBITS, elf.SHF_ALLOC | elf.SHF_WRITE, 16, b"", 70000)
    obj = elf.ElfObject((zeros,), (elf.ElfSymbol.null(), elf.ElfSymbol(
        "zeros", 1, 0, 70000, elf.STB_GLOBAL, elf.STT_OBJECT)), machine)
    data = link_shared_library([obj])
    assert len(data) < 70000
    row = _Image(data).segment(_Image(data).symbols["zeros"][4] + 69999)
    assert row[1] == elf.PF_R | elf.PF_W and row[6] - row[5] >= 70000


def _with_relocation(kind, *, flags=elf.SHF_ALLOC | elf.SHF_EXECINSTR, undefined=False, machine=elf.EM_X86_64,
                     name=".text", binding=elf.STB_GLOBAL):
    symbol = (elf.ElfSymbol("other", 0, 0, 0, binding, elf.STT_NOTYPE) if undefined
              else elf.ElfSymbol("other", 1, 0, 8, binding, elf.STT_OBJECT))
    section = elf.ElfSection(name, elf.SHT_PROGBITS, flags, 8, bytes(16),
                             relocations=(elf.ElfRelocation(0, 1, kind, 0),) if kind else ())
    return elf.ElfObject((section,), (elf.ElfSymbol.null(), symbol), machine)


@pytest.mark.parametrize("obj, message", [
    (_with_relocation(elf.R_X86_64_32S), "not position independent"),
    (_with_relocation(elf.R_X86_64_TPOFF32), "not position independent"),
    (_with_relocation(elf.R_X86_64_64), "holds an address"),
    (_with_relocation(elf.R_X86_64_PC32, undefined=True), "without the global offset table: other"),
    (_with_relocation(0, name=".tdata", flags=elf.SHF_ALLOC | elf.SHF_WRITE | elf.SHF_TLS), "thread-local storage"),
])
def test_code_that_cannot_load_anywhere_is_refused(obj, message):
    with pytest.raises(elf.ElfError, match=message):
        link_shared_library([obj], host_import_symbols=("other",))


def test_strong_imports_are_named_and_weak_ones_may_be_absent():
    strong = _with_relocation(elf.R_X86_64_GOTPCREL, undefined=True)
    with pytest.raises(elf.ElfError, match="undefined shared-library symbols: other"):
        link_shared_library([strong])
    assert _Image(link_shared_library([strong], host_import_symbols=("other",))).symbols["other"][1] >> 4 == elf.STB_GLOBAL
    weak = _with_relocation(elf.R_X86_64_GOTPCREL, undefined=True, binding=elf.STB_WEAK)
    assert _Image(link_shared_library([weak])).symbols["other"][1] >> 4 == elf.STB_WEAK


def test_published_names_are_the_runtime_modules_c_functions():
    """The list is written down, so it must follow the modules that define the names."""
    from pcc.backend.darwin_c_library import DARWIN_C_LIBRARY
    from pcc.frontends.python.owned_runtime_build import runtime_modules

    private = ("pcc_", "py_", "Py", "_Py", "g_", "__pcc")
    for target, machine in ((X86, elf.EM_X86_64), (ARM, elf.EM_AARCH64), ("arm64-apple-darwin", None)):
        defined = set()
        for module in runtime_modules(str(ROOT / "pcc" / "runtime"), target):
            if not module.startswith("freestanding_"):
                continue
            tree = ast.parse((ROOT / "pcc/runtime/py" / (module + ".py")).read_text("utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in (
                        "c_abi_export", "c_abi_typed_export", "c_abi_variadic_export", "define_global_i64",
                        "define_global_i64_array", "define_global_ptr_null", "define_global_ptr_to_global"):
                    defined.add(ast.literal_eval(node.args[0]))
        internal = {"_start"}
        if machine is None:
            assert all(name.startswith("_") for name in DARWIN_C_LIBRARY)
            names = tuple(name[1:] for name in DARWIN_C_LIBRARY)
        else:
            # Only Darwin also exposes its spelling of the standard streams.
            internal.update(("__stdinp", "__stdoutp", "__stderrp"))
            names = c_library_names(machine)
        assert len(names) == len(set(names))
        assert set(names) == {name for name in defined if not name.startswith(private)} - internal


@BOTH
def test_pic_complex_imports_follow_the_target_runtime(target):
    functions = ("ccos", "ccosh", "conj", "csin", "csinh", "ctan", "ctanh")
    types = [("float", "f")]
    if target == X86:
        types.append(("long double", "l"))
    names = []
    declarations = ["#include <complex.h>"]
    for scalar, suffix in types:
        for base in functions:
            name = base + suffix
            names.append(name)
            declarations.append(f"{scalar} complex (*call_{name})({scalar} complex) = {name};")
    obj = _object("\n".join(declarations) + "\n", target)
    exports = exports_for_libraries({"dlopen"}, obj.machine)
    image = _Image(link_shared_library([obj], host_import_symbols=exports))
    assert sorted(n for n, row in image.symbols.items() if n and not row[3]) == sorted(names)
    assert all(image.find(name) for name in names)


def test_arm64_does_not_publish_x87_complex_functions():
    # A foreign object can name an import even if complex.h omits the prototype.
    obj = _object("extern void ctanl(void); void (*entry)(void) = ctanl;\n", ARM)
    with pytest.raises(elf.ElfError, match="undefined shared-library symbols: ctanl"):
        link_shared_library([obj], host_import_symbols=c_library_names(elf.EM_AARCH64))


def test_only_a_program_that_opens_libraries_publishes_the_c_library():
    assert exports_for_libraries({"malloc", "dlerror"}, elf.EM_X86_64) == ()
    assert exports_for_libraries({"dlopen"}, elf.EM_AARCH64) == c_library_names(elf.EM_AARCH64)
    # An import of an extension module opens one if the program has the C API.
    importer = {"py_native_extension_import"}
    assert exports_for_libraries(importer, elf.EM_X86_64) == ()
    assert exports_for_libraries(importer, elf.EM_X86_64, extensions=True) == c_library_names(elf.EM_X86_64)


@BOTH
def test_the_command_line_writes_a_shared_library(target, tmp_path):
    from pcc.driver.cli_core import cli_main

    source = tmp_path / "plugin.c"
    source.write_text(SOURCE)
    output = tmp_path / "plugin.so"
    assert cli_main(["--no-cache", "--target", target, "--emit-shared", str(output), str(source)]) == 0
    image = _Image(output.read_bytes())
    assert image.header[2] == (elf.EM_X86_64 if target == X86 else elf.EM_AARCH64)
    # atexit becomes the library's own function, so that closing the library runs its handlers.
    assert sorted(name for name, row in image.symbols.items() if name and row[3] == 0) == [
        "__cxa_atexit", "__cxa_finalize", "malloc", "strlen"]
    assert image.find("atexit") == 0 and image.dynamic[elf_shared.DT_FINI_ARRAYSZ] == 8
    if os.name == "posix":  # Windows has no permission to execute a file
        assert output.stat().st_mode & 0o777 == 0o755
    assert sorted(path.name for path in tmp_path.iterdir()) == ["plugin.c", "plugin.so"]


@pytest.mark.parametrize("name, source, arguments, message", [
    ("missing.c", "int other(void); int f(void) { return other(); }", (), "undefined shared-library symbols: other"),
    ("local.c", "_Thread_local int n; int f(void) { return ++n; }", (), "TLS"),
    ("wrong.c", "int f(void) { return 1; }", ("--link-arg", "-lz"), "does not support link argument '-lz'"),
    ("plus.cpp", "int f() { return 1; }", (), "do not support C++ yet"),
])
def test_the_command_line_refuses_what_it_cannot_link(name, source, arguments, message, tmp_path, capsys):
    from pcc.driver.cli_core import cli_main

    path = tmp_path / name
    path.write_text(source)
    output = tmp_path / "refused.so"
    assert cli_main(["--no-cache", "--target", X86, *arguments, "--emit-shared", str(output), str(path)]) == 1
    assert message in capsys.readouterr().err
    assert not output.exists()

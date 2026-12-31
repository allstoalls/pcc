"""Real shared-library publication/loading with no compiler-tool fallback."""

import builtins
import ctypes
import math
import os
import platform
import threading
from pathlib import Path

import pytest

from pcc.backend import BackendUnavailable, macho_spec as spec


_HOST = os.sys.platform == "darwin" and platform.machine() == "arm64"
_NATIVE = pytest.mark.pcc_gate(unavailable=None if _HOST else "requires owned Darwin arm64 shared libraries")


@pytest.fixture(autouse=True)
def forbid_compiler_fallback(monkeypatch):
    from pcc.api import CEvaluator

    original = builtins.__import__

    def checked(name, *args, **kwargs):
        if name == "llvmlite" or name.startswith("llvmlite."):
            raise AssertionError("owned shared publication imported " + name)
        return original(name, *args, **kwargs)

    def forbidden(*args, **kwargs):
        raise AssertionError("owned API requested a system C compiler")

    monkeypatch.setattr(builtins, "__import__", checked)
    monkeypatch.setattr(CEvaluator, "_system_cc", forbidden)
    monkeypatch.delenv("PCC_BACKEND", raising=False)


def _source(tmp_path, text, name="source.c"):
    path = tmp_path / name
    path.write_text(text)
    return path


@_NATIVE
def test_public_shared_artifact_is_signed_loadable_dylib(tmp_path):
    from pcc import build
    from pcc.backend.macho_codesign import parse_signature

    source = _source(tmp_path, "int value=4; int add(int a,int b){return a+b;} int *address(void){return &value;}")
    artifact = build(source, kind="sharedlib", out_dir=tmp_path / "output", use_compile_cache=False)
    data = Path(artifact.output_path).read_bytes()
    obj = spec.parse_object(data)
    assert artifact.kind == "sharedlib" and artifact.backend == "self"
    assert obj.header["filetype"] == spec.MH_DYLIB
    assert spec.LC_MAIN not in [command.cmd for command in obj.commands]
    assert spec.LC_DYLD_EXPORTS_TRIE in [command.cmd for command in obj.commands]
    assert parse_signature(data).exec_seg_flags == 0
    assert not any(section["segname_str"] == "__PAGEZERO" for section in obj.sections())
    library = ctypes.CDLL(artifact.output_path)
    assert library.add(3, 4) == 7
    library.address.restype = ctypes.POINTER(ctypes.c_int32)
    pointer = library.address()
    assert pointer.contents.value == 4
    pointer.contents.value = 99
    assert ctypes.c_int32.in_dll(library, "value").value == 99


@_NATIVE
def test_explicit_accelerate_framework_preserves_libsystem_bindings(tmp_path):
    """Darwin two-level namespace, LC_LOAD_DYLIB and DYLD_CHAINED_IMPORT."""
    from pcc import build
    from pcc.backend.macho_shared import framework_imports
    from tests.test_macho_extension_symbols import _imports

    args = ["-framework", "Accelerate"]
    source = _source(tmp_path, """
        extern void cblas_dgemm(int,int,int,int,int,int,double,const double*,int,
                                const double*,int,double,double*,int);
        extern void cblas_daxpy(int,double,const double *,int,double *,int);
        extern double sqrt(double);
        double run(double multiplier) {
            double a[] = {1,2,3,4};
            double b[] = {2,3,4,5};
            double c[] = {0,0,0,0};
            cblas_dgemm(101,111,111,2,2,2,1.,a,2,b,2,0.,c,2);
            cblas_daxpy(4,multiplier,a,1,c,1);
            return c[0]+c[1]+c[2]+c[3]+sqrt(multiplier);
        }
    """)
    with pytest.raises(BackendUnavailable, match="unsupported libSystem import"):
        build(source, kind="sharedlib", out_dir=tmp_path, use_compile_cache=False)
    assert framework_imports(["_cblas_dgemm", "_malloc", "_absent"], args) == {"_cblas_dgemm": "Accelerate"}
    artifact = build(source, kind="sharedlib", out_dir=tmp_path, link_args=args, use_compile_cache=False)
    data = Path(artifact.output_path).read_bytes()
    obj = spec.parse_object(data)
    libraries = [c.raw[24:].split(b"\0", 1)[0] for c in obj.commands if c.cmd == spec.LC_LOAD_DYLIB]
    assert libraries == [b"/usr/lib/libSystem.B.dylib",
                         b"/System/Library/Frameworks/Accelerate.framework/Versions/A/Accelerate"]
    assert "_sqrt" not in _imports(data)
    # freestanding_libc_numeric.o owns sqrt and calls pcc_errno_set.
    # freestanding_errno.o imports only Darwin's errno slot and TLS bootstrap.
    defined = {row["name"] for row in obj.symbols() if row["n_type"] & spec.N_TYPE == spec.N_SECT}
    assert {"_sqrt", "_pcc_errno_set", "_pcc_errno_storage"} <= defined
    ordinals = {"___error": 1, "__tlv_bootstrap": 1, "_cblas_daxpy": 2, "_cblas_dgemm": 2}
    assert {name: value[0] for name, value in _imports(data).items()} == ordinals
    assert {s["name"]: s["n_desc"] >> 8 for s in obj.symbols()
            if s["n_type"] & spec.N_TYPE == spec.N_UNDF} == ordinals
    loaded = ctypes.CDLL(artifact.output_path)
    loaded.run.argtypes = (ctypes.c_double,)
    loaded.run.restype = ctypes.c_double
    assert loaded.run(4.) == 116.


@_NATIVE
def test_each_requested_framework_provides_its_own_symbols(tmp_path):
    from pcc import build
    from pcc.backend.macho_shared import framework_imports
    from tests.test_macho_extension_symbols import _imports

    args = ["-framework", "CoreFoundation", "-framework", "Accelerate", "-framework", "CoreFoundation"]
    source = _source(tmp_path, """
        #include <CoreFoundation/CoreFoundation.h>
        extern double cblas_ddot(int, const double *, int, const double *, int);
        int zone(char *name, int size) {
            CFTimeZoneRef zone = CFTimeZoneCopySystem();
            Boolean copied = CFStringGetCString(CFTimeZoneGetName(zone), name, size, kCFStringEncodingUTF8);
            CFRelease(zone);
            return copied;
        }
        double dot(void) { double a[] = {1, 2, 3}, b[] = {4, 5, 6}; return cblas_ddot(3, a, 1, b, 1); }
        long units(void) {
            CFStringRef s = CFStringCreateWithCString(kCFAllocatorDefault, "h\\xc3\\xa9llo", kCFStringEncodingUTF8);
            CFIndex length = CFStringGetLength(s);
            CFRelease(s);
            return length;
        }
    """)
    assert framework_imports(["_CFRelease", "_cblas_ddot", "_absent"], args) == {
        "_CFRelease": "CoreFoundation", "_cblas_ddot": "Accelerate"}
    artifact = build(source, kind="sharedlib", out_dir=tmp_path, link_args=args, use_compile_cache=False)
    data = Path(artifact.output_path).read_bytes()
    libraries = [c.raw[24:].split(b"\0", 1)[0] for c in spec.parse_object(data).commands
                 if c.cmd == spec.LC_LOAD_DYLIB]
    assert libraries == [b"/usr/lib/libSystem.B.dylib",
                         b"/System/Library/Frameworks/Accelerate.framework/Versions/A/Accelerate",
                         b"/System/Library/Frameworks/CoreFoundation.framework/Versions/A/CoreFoundation"]
    ordinals = {name: value[0] for name, value in _imports(data).items()}
    assert ordinals["_cblas_ddot"] == 2
    assert ordinals["_CFRelease"] == ordinals["_kCFAllocatorDefault"] == 3
    loaded = ctypes.CDLL(artifact.output_path)
    loaded.dot.restype = ctypes.c_double
    loaded.units.restype = ctypes.c_long
    name = ctypes.create_string_buffer(256)
    assert loaded.zone(name, len(name)) == 1
    assert os.path.realpath("/etc/localtime").endswith("/" + name.value.decode())
    assert loaded.dot() == 32.
    assert loaded.units() == 5


def test_unknown_frameworks_are_refused():
    from pcc.backend.macho_shared import validate_link_args

    assert validate_link_args(["-lm", "-framework", "Security"]) == ["Security"]
    with pytest.raises(BackendUnavailable, match="unsupported Darwin framework: 'AppKit'"):
        validate_link_args(["-framework", "AppKit"])
    with pytest.raises(BackendUnavailable, match="missing Darwin framework name"):
        validate_link_args(["-framework"])


@_NATIVE
def test_owned_shared_module_merges_translation_units_and_private_symbols(tmp_path):
    from pcc import module

    first = _source(tmp_path, "static int value=3; int left(int x){return value+x;}", "first.c")
    second = _source(tmp_path, "static int value=7; int left(int x); int right(int x){return value+left(x);}", "second.c")
    loaded = module([first, second])
    assert loaded.left(4) == 7
    assert loaded.right(4) == 14


@_NATIVE
def test_cpp_shared_allocation_defaults_are_private(tmp_path):
    from pcc import build

    source = _source(tmp_path, """
        extern "C" int value(int n) {
            int *p = new int(n);
            int result = *p;
            delete p;
            return result;
        }
    """, "allocate.cpp")
    artifact = build(source, kind="sharedlib", out_dir=tmp_path / "output", use_compile_cache=False)
    image = spec.parse_object(Path(artifact.output_path).read_bytes())
    imports = {s["name"] for s in image.symbols() if s["n_type"] & spec.N_TYPE == spec.N_UNDF}
    assert not any(s.startswith(("__Zn", "__Zd")) for s in imports)
    loaded = ctypes.CDLL(artifact.output_path)
    assert loaded.value(42) == 42
    for name in ("_Znwm", "_ZdlPvm", "_ZSt7nothrow"):
        with pytest.raises(AttributeError):
            getattr(loaded, name)


def _exporting_library(artifact, path, export):
    """A shared library of one C++ object that exports one function."""
    from pcc.backend.darwin_c_runtime import standalone_library_inputs
    from pcc.backend.macho_shared import link_shared_library
    from pcc.frontends.cpp.shared import darwin_shared_inputs

    target = "arm64-apple-darwin"
    inputs, exports = darwin_shared_inputs(
        [Path(artifact.output_path).read_bytes()], target, export_symbols=(export,))
    inputs, exports = standalone_library_inputs(inputs, target, exports)
    path.write_bytes(link_shared_library(inputs, target=target, identity=str(path), export_symbols=exports))
    return path


@_NATIVE
def test_cpp_shared_library_handles_its_own_exceptions_in_every_thread(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    from pcc import build

    text = """
        #include <stdexcept>
        struct Counter { int *n; Counter(int *p) : n(p) { ++*n; } ~Counter() { --*n; } };
        static int fail(int k, int *live) {
            Counter c(live);
            if (k % 3 == 0) throw k;
            if (k % 3 == 1) throw std::runtime_error("odd");
            return k;
        }
        static int again(int k, int *live) {
            try { return fail(k, live); }
            catch (...) { Counter c(live); if (k % 2) throw; return SCALE; }
        }
        extern "C" int run(int count) {
            int live = 0, sum = 0;
            for (int k = 0; k < count; ++k) {
                try { sum += again(k, &live); }
                catch (int e) { sum += e * SCALE; }
                catch (const std::exception &e) { sum += e.what()[0]; }
            }
            return live ? -1 : sum;
        }
    """
    loaded = []
    for scale in (10, 1000):
        source = _source(tmp_path, text.replace("SCALE", str(scale)), f"unit{scale}.cpp")
        artifact = build(source, kind="object", out_dir=tmp_path / str(scale), use_compile_cache=False)
        path = _exporting_library(artifact, tmp_path / f"library{scale}.dylib", "_run")
        loaded.append((scale, ctypes.CDLL(str(path))))

    def expected(count, scale):
        total = 0
        for k in range(count):
            if k % 3 == 2:
                total += k
            elif k % 2 == 0:
                total += scale
            else:
                total += k * scale if k % 3 == 0 else ord("o")
        return total

    with ThreadPoolExecutor(8) as pool:
        jobs = [(pool.submit(library.run, count), count, scale)
                for count in range(200, 260) for scale, library in loaded]
        for job, count, scale in jobs:
            assert job.result() == expected(count, scale)


@_NATIVE
def test_cpp_shared_extension_preserves_its_explicit_exports(tmp_path):
    from pcc import build

    source = _source(tmp_path, """
        extern "C" int helper(int n) {
            int *p = new int(n);
            int result = *p;
            delete p;
            return result;
        }
        extern "C" int entry() { return helper(42); }
    """, "extension.cpp")
    artifact = build(source, kind="object", out_dir=tmp_path / "obj", use_compile_cache=False)
    loaded = ctypes.CDLL(str(_exporting_library(artifact, tmp_path / "extension.dylib", "_entry")))
    assert loaded.entry() == 42
    with pytest.raises(AttributeError):
        loaded.helper


@_NATIVE
def test_cpp_shared_replacement_wins_over_allocation_default(tmp_path):
    from pcc import module

    source = _source(tmp_path, """
        extern "C" void *malloc(unsigned long);
        int allocations;
        void *operator new(unsigned long n) { ++allocations; return malloc(n); }
        extern "C" int value(int n) {
            int *p = new int(n);
            int result = *p;
            delete p;
            return result + allocations;
        }
    """, "replace.cpp")
    loaded = module(source)
    assert loaded.value(41) == 42
    assert loaded.value(41) == 43


@_NATIVE
def test_owned_shared_modules_keep_independent_global_state(tmp_path):
    from pcc import module

    first = module(_source(tmp_path, "int value=1; int advance(void){return ++value;}", "one.c"))
    second = module(_source(tmp_path, "int value=10; int advance(void){return ++value;}", "two.c"))
    assert first.advance() == 2
    assert second.advance() == 11
    assert first.advance() == 3


@_NATIVE
def test_owned_shared_library_can_have_only_private_data(tmp_path):
    from pcc import build

    artifact = build(_source(tmp_path, "static int value=4;"), kind="sharedlib", use_compile_cache=False)
    assert artifact.exports == []
    assert spec.parse_object(Path(artifact.output_path).read_bytes()).header["filetype"] == spec.MH_DYLIB
    assert ctypes.CDLL(artifact.output_path)._handle


@_NATIVE
def test_owned_shared_library_owns_math_and_string_calls(tmp_path):
    from pcc import module
    from tests.test_macho_extension_symbols import _imports, _exports

    source = _source(tmp_path, "#include <math.h>\nint length(char *x){return strlen(x);} double sine(double x){return sin(x);}")
    loaded = module(source, libs=["m", "c"], link_args=["-lSystem"])
    loaded.sine.restype = ctypes.c_double
    loaded.sine.argtypes = [ctypes.c_double]
    assert loaded.length(b"ABCDE") == 5
    assert loaded.sine(0.25) == pytest.approx(math.sin(0.25))
    assert loaded.__pcc_artifact__.libs == ["m", "c"]
    image = Path(loaded.__pcc_artifact__.output_path).read_bytes()
    assert {"_strlen", "_sin"}.isdisjoint(_imports(image))
    assert set(_exports(image)) == {"_length", "_sine"}


@_NATIVE
def test_owned_shared_library_preserves_zero_initialized_data_and_pointer_rebases(tmp_path):
    from pcc import module

    source = _source(tmp_path, "char zeros[70000]; char *inside=&zeros[60000]; int read(void){return zeros[69999]+*inside;} int update(void){zeros[69999]=9;*inside=7;return read();}")
    loaded = module(source)
    assert loaded.read() == 0
    assert loaded.update() == 16


@_NATIVE
def test_owned_shared_publisher_preserves_virtual_bss_and_compact_linkedit(tmp_path):
    from pcc.backend.arm64_asm_driver import assemble_file
    from pcc.backend.native_object import NativeObject
    from pcc.backend.macho_shared import link_shared_library
    from pcc.backend.macho_obj import Section, TextSymbol

    assembly = '''.section __TEXT,__text,regular,pure_instructions
.globl _read
_read:
  adrp x9, _zeros@PAGE
  add x9, x9, _zeros@PAGEOFF
  ldr w0, [x9]
  ret
.section __DATA,__data
.p2align 3
.globl _inside
_inside:
  .quad _zeros+60000
'''
    sections, undefined = assemble_file(assembly)
    sections.append(Section(sectname="__bss", segname="__DATA", flags=spec.S_ZEROFILL,
                            zerofill_size=70000, symbols=(TextSymbol("_zeros", 0),)))
    obj = NativeObject.from_sections(sections, undefined=[name for name in undefined if name != "_zeros"])
    path = tmp_path / "bss.dylib"
    data = link_shared_library([obj], target="arm64-apple-darwin", identity=str(path))
    path.write_bytes(data)
    assert len(data) < 70000
    loaded = ctypes.CDLL(str(path))
    assert loaded.read() == 0
    zeros = ctypes.c_int32.in_dll(loaded, "zeros")
    inside = ctypes.c_void_p.in_dll(loaded, "inside").value
    assert inside == ctypes.addressof(zeros) + 60000
    assert ctypes.string_at(inside, 1) == b"\0"
    zeros.value = 55
    assert loaded.read() == 55


@_NATIVE
def test_owned_shared_library_registers_tls_and_exports_thread_local_data(tmp_path):
    from pcc import module

    source = _source(tmp_path, "_Thread_local int value=4; int read(void){return value;} int advance(void){return ++value;} int *address(void){return &value;}")
    loaded = module(source)
    assert loaded.advance() == 5
    loaded.address.restype = ctypes.POINTER(ctypes.c_int32)
    assert loaded.address().contents.value == 5
    # Darwin dlsym exposes the TLV descriptor. The C accessor resolves that
    # descriptor to this thread's storage rather than reading its thunk word.
    assert ctypes.c_void_p.in_dll(loaded._lib, "value").value
    values = []

    def child():
        values.extend((loaded.read(), loaded.advance(), loaded.read()))

    thread = threading.Thread(target=child)
    thread.start()
    thread.join(timeout=10)
    assert not thread.is_alive()
    assert values == [4, 5, 5]
    assert loaded.read() == 5


@_NATIVE
@pytest.mark.parametrize("options", [{"libs": ["z"]}, {"link_args": ["-Wl,-undefined,dynamic_lookup"]}])
def test_public_shared_api_rejects_unsupported_link_inputs(tmp_path, options):
    from pcc import build

    source = _source(tmp_path, "int answer(void){return 42;}")
    output = tmp_path / "output"
    with pytest.raises(BackendUnavailable, match="does not support link argument"):
        build(source, kind="sharedlib", out_dir=output, **options)
    assert not (output / "libpcc_module.dylib").exists()


@_NATIVE
def test_public_shared_api_rejects_missing_nonplatform_import(tmp_path):
    from pcc import build

    source = _source(tmp_path, "int missing_owned_api_symbol(void); int answer(void){return missing_owned_api_symbol();}")
    with pytest.raises(BackendUnavailable, match="unsupported libSystem import"):
        build(source, kind="sharedlib")


@pytest.mark.parametrize("target", ["x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu", "x86_64-pc-windows-msvc"])
def test_owned_shared_publisher_fails_explicitly_at_other_platforms(target):
    from pcc.backend.macho_shared import link_shared_library

    with pytest.raises(BackendUnavailable, match="Darwin arm64 host"):
        link_shared_library([], target=target, identity="unsupported.dylib")


CPP_LIBRARY = (
    ("first.cpp", '''
inline int twice(int value) { int step(int); return step(value) * 2; }
int first(int value) { return twice(value) + 1; }
'''),
    ("second.cpp", '''
inline int twice(int value) { int step(int); return step(value) * 2; }
int calls;
int step(int value) { ++calls; return value; }
int first(int);
extern "C" int entry(int value) { return first(value) * 100 + twice(value) * 10 + calls; }
'''),
)


def _cpp_objects():
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.c.codegen.c_codegen import CCodeGenerator, postprocess_ir_text
    from pcc.frontends.c.passes.context import PassContext
    from pcc.frontends.cpp import CppParser

    target, objects = "arm64-apple-darwin", []
    for name, source in CPP_LIBRARY:
        generator = CCodeGenerator(translation_unit_name=name,
                                   pass_ctx=PassContext(opt_level=0, target_triple=target))
        generator.generate_code(CppParser(target_triple=target).parse(source, name))
        objects.append(emit_owned_object(postprocess_ir_text(str(generator.module)), target))
    return objects


@_NATIVE
def test_named_exports_keep_the_other_definitions_inside_the_library(tmp_path):
    from pcc.backend import BackendUnavailable
    from pcc.backend.macho_shared import link_shared_library

    def link(**options):
        return link_shared_library(_cpp_objects(), target="arm64-apple-darwin", identity=str(tmp_path), **options)

    path = tmp_path / "extension.dylib"
    path.write_bytes(link(export_symbols=("_entry",)))
    loaded = ctypes.CDLL(str(path))
    assert loaded.entry(3) == 762
    # Neither the inline function nor the ordinary ones can be looked up.
    for name in ("_Z5twicei", "_Z5firsti", "_Z4stepi", "calls"):
        with pytest.raises(AttributeError):
            getattr(loaded, name)
    # An exported weak definition needs dyld to choose one for all images.
    for options in ({}, {"export_symbols": ("__Z5twicei",)}):
        with pytest.raises(BackendUnavailable, match="weak-definition coalescing"):
            link(**options)
    with pytest.raises(BackendUnavailable, match="does not define its exports: _absent"):
        link(export_symbols=("_absent",))

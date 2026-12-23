"""Concrete scalar associated consts; not the upstream macro or crate."""
from hashlib import sha256
from pathlib import Path
import re
import subprocess
import tarfile

import pytest

from pcc.frontends.rust import RustError, compile_rust

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / "projects/orjson-3.13.0-build-sources/registry/associative-cache-3.0.1.crate"
ARCHIVE_SHA = "138b4febdc7d0135523c55358c97361fd45089bc65fe859ef21a58d0892deb00"


def capacity_source():
    assert sha256(ARCHIVE.read_bytes()).hexdigest() == ARCHIVE_SHA
    with tarfile.open(ARCHIVE, "r:gz") as archive:
        lib = archive.extractfile("associative-cache-3.0.1/src/lib.rs").read()
        capacity = archive.extractfile("associative-cache-3.0.1/src/capacity.rs").read()
    declaration = re.search(rb"pub trait Capacity \{.*?\n\}", lib, re.S).group().decode()
    assert "const CAPACITY: usize;" in declaration
    pairs = [(name.decode(), int(value)) for name, value in re.findall(
        rb"^    (Capacity[0-9]+) => ([0-9]+);$", capacity, re.M)]
    assert pairs == [("Capacity" + str(1 << n), 1 << n) for n in range(14)]
    # Authored braced nominal types with an unused u8 marker, not expansion/admission of the upstream
    # unit-struct macro. Required declaration and values are original bytes.
    source = declaration + "\n"
    for name, value in pairs:
        source += f"struct {name}{{marker:u8}} impl Capacity for {name}{{const CAPACITY:usize={value};}}\n"
        source += f'#[no_mangle] pub extern "C" fn get_{name}()->u64{{<{name} as Capacity>::CAPACITY as u64}}\n'
    return source, pairs


def test_upstream_capacity_required_constants_have_exact_typed_ir():
    source, pairs = capacity_source()
    result = compile_rust(source, experimental_rustc_checked=True)
    for name, value in pairs:
        symbol = result.symbols.get("get_" + name, "get_" + name)
        body = re.search(r"define[^\n]*@" + re.escape(symbol) + r"\([^)]*\)[^{]*\{([^}]+)\}", result.ir_text)
        assert body and f"ret i64 {value}" in body.group(1)
    assert result.emit_object().startswith(b"\x7fELF")


def test_concrete_trait_identity_and_full_width_literal_bounds():
    source = ("trait A{const N:usize;} trait B{const N:usize;} struct R{marker:u8}"
              "impl A for R{const N:usize=0;} impl B for R{const N:usize=18446744073709551615usize;}"
              "fn zero()->usize{<R as A>::N} fn max()->usize{<R as B>::N}")
    result = compile_rust(source, experimental_rustc_checked=True)
    assert "ret i64 0" in result.ir_text
    assert re.search(r"ret i64 (18446744073709551615|-1)", result.ir_text)


INVALID = (
    ("trait T{const N:usize;} struct R{marker:u8} impl T for R{}", "missing required"),
    ("trait T{const N:usize;const N:usize;}", "duplicate trait associated"),
    ("trait T{const N:usize;fn N();}", "duplicate trait associated"),
    ("trait T{const N:usize;type N;}", "duplicate trait associated"),
    ("trait T{const N:usize;} struct R{marker:u8} impl T for R{const N:usize=1;const N:usize=2;}", "duplicate trait implementation"),
    ("trait T{} struct R{marker:u8} impl T for R{const N:usize=1;}", "not a member"),
    ("trait T{const N:usize;} struct R{marker:u8} impl T for R{const N:u64=1;}", "associated constants"),
    ("trait T{const N:usize;} struct R{marker:u8} impl T for R{const N:usize=1u64;}", "usize literal"),
    ("trait T{const N:usize;} struct R{marker:u8} impl T for R{const N:usize=18446744073709551616;}", "out of range"),
    ("trait T{const N:usize;} struct R{marker:u8} impl T for R{const N:usize=-1;}", "integer literal"),
    ("trait T{const N:usize;} struct R{marker:u8} impl T for R{const N:usize=1+2;}", "expected ';'"),
    ("trait T{const N:usize=1;}", "expected ';'"),
    ("trait T{const N:usize;} struct R{marker:u8} fn f()->usize{<R as T>::N}", "no concrete implementation"),
    ("trait T{const N:usize;} struct R{marker:u8} impl T for R{const N:usize=1;} fn f()->usize{<R as T>::M}", "qualified trait items"),
    ("trait T{const N:usize;} struct R{marker:u8} impl T for R{const N:usize=1;} fn f()->usize{<R as T>::N()}", "unknown trait associated method"),
    ("trait T{const N:usize;} struct R{marker:u8} impl T for R{const N:usize=1;} fn f()->usize{<R as T>::N::<u64>}", "generic associated items require a direct call"),
    ("trait T{const N:usize;} struct R{marker:u8} impl T for R{const N:usize=1;} fn f(){<R as T>::N=2;}", "assignment target"),
    ("trait T{const N:u64;}", "associated types"),
    ("struct R{marker:u8} impl R{const N:usize=1;}", "associated constants in impls"),
    ("trait T{const N:usize;} struct R<X>{x:X} impl<X> T for R<X>{const N:usize=1;}", "concrete local non-generic owner"),
    ("trait T{const N:usize;} trait Child:T{}", "supertrait"),
    ("mod m{pub trait T{const N:usize;}}", "module-scoped"),
    ("trait T{fn f();} struct R{marker:u8} impl T for R{fn f(){}} fn g(){let x=<R as T>::f;}", "qualified trait items"),
)


@pytest.mark.parametrize("source,match", INVALID)
def test_reject_unimplemented_or_invalid_associated_constant_before_ir(source, match, monkeypatch):
    from pcc.frontends.rust.lowering import Lowerer
    monkeypatch.setattr(Lowerer, "lower", lambda *args: pytest.fail("invalid associated const reached IR"))
    with pytest.raises(RustError, match=match):
        compile_rust(source, experimental_rustc_checked=True)


@pytest.mark.integration
@pytest.mark.xdist_group(name='rust-native-reference')
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_upstream_capacity_native_c_abi_values(tmp_path, monkeypatch):
    from pcc.backend.elf_x86_64 import link_static_executable, parse_relocatable
    from pcc.backend.x86_64_asm_driver import assemble_file
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator

    source, pairs = capacity_source()
    source += ('trait Lower{const N:usize;} trait Upper{const N:usize;} struct Bound{marker:u8}'
               'impl Lower for Bound{const N:usize=0;} '
               'impl Upper for Bound{const N:usize=18446744073709551615usize;} '
               '#[no_mangle] pub extern "C" fn get_Lower()->u64{<Bound as Lower>::N as u64} '
               '#[no_mangle] pub extern "C" fn get_Upper()->u64{<Bound as Upper>::N as u64}')
    pairs += [("Lower", 0), ("Upper", (1 << 64) - 1)]
    c = "\n".join(f"extern unsigned long get_{name}(void);" for name, _ in pairs)
    c += "\nint observe(void){\n" + "\n".join(
        f"if(get_{name}()!={value}UL)return {index + 1};" for index, (name, value) in enumerate(pairs))
    c += "\nreturn 0;}"
    observer = tmp_path / "observer.c"
    observer.write_text(c)
    def forbidden(*args, **kwargs):
        raise AssertionError("owned compiler/link attempted external process")
    # The C observer may go through the native compiler of a CI job.
    compiler = CEvaluator(backend="self", target_triple="x86_64-unknown-linux-gnu")
    units = compiler.compile_translation_units(
        [TranslationUnit(observer.name, str(observer), c)], use_system_cpp=False, use_compile_cache=False)
    output = tmp_path / "observer.o"
    compiler.emit_compiled_units(units, emit_obj=str(output), optimize=False)
    with monkeypatch.context() as patch:
        patch.setattr(subprocess, "Popen", forbidden)
        result = compile_rust(source, experimental_rustc_checked=True)
        obj = result.emit_object()
        startup = assemble_file(""".intel_syntax noprefix
.text
.globl _start
_start:
 call observe
 mov edi,eax
 mov eax,60
 syscall
""")
        image = link_static_executable([parse_relocatable(obj), parse_relocatable(output.read_bytes()), startup])
    (tmp_path / "source.rs").write_text(source)
    (tmp_path / "capacity.ll").write_text(result.ir_text)
    (tmp_path / "capacity.o").write_bytes(obj)
    binary = tmp_path / "program"
    binary.write_bytes(image)
    binary.chmod(0o700)
    run = subprocess.run([str(binary)], env={}, capture_output=True, timeout=5)
    assert (run.returncode, run.stdout, run.stderr) == (0, b"", b"")

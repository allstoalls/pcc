"""Go package math/bits, hash/crc32 and Rust primitive methods.

https://pkg.go.dev/math/bits
https://pkg.go.dev/hash/crc32#ChecksumIEEE
https://doc.rust-lang.org/std/primitive.u64.html
https://doc.rust-lang.org/std/primitive.f64.html
"""
import os
import shutil
import subprocess

import pytest

from pcc.driver.cli_core import cli_main
from pcc.frontends.go import GoDiagnostic, compile_go_packages
from pcc.frontends.rust import RustError, compile_rust

GO = """package main
import (
    b "math/bits"
    "hash/crc32"
    "math"
)
func checksum(s string) uint32 { return crc32.ChecksumIEEE([]byte(s)) }
func main() {
    println(b.LeadingZeros8(0), b.LeadingZeros16(1), b.Len(0), b.TrailingZeros32(0))
    println(b.OnesCount64(0xffffffffffffffff), b.ReverseBytes32(0x12345678), b.Reverse16(3))
    println(b.RotateLeft8(3,-1), b.RotateLeft64(1,127), b.RotateLeft32(42,32))
    println(checksum("123456789"), checksum("a\\x00b"), crc32.ChecksumIEEE(nil))
    a := [3]byte{1,2,3}
    println(crc32.ChecksumIEEE(a[:]), crc32.ChecksumIEEE([]byte{1,2,3}))
    println(math.Sqrt(81)==9, math.Copysign(1,-1)==-1, math.Hypot(3,4)==5)
    println(math.Pow(2, 8)==256, math.Sin(math.Pi/2)==1, b.UintSize, crc32.Size, crc32.IEEE==0xedb88320)
}
"""

RUST = """fn value(x: f64) -> f64 { x.sqrt() }
fn main() {
    println!("{} {} {}", 0u8.leading_zeros(), u32::trailing_zeros(0), 0i64.count_zeros());
    println!("{} {} {}", (-1i64).count_ones(), 0x12345678u32.swap_bytes(), u8::reverse_bits(3));
    println!("{} {} {}", 3u8.rotate_right(1), 1u64.rotate_left(127), 42u32.rotate_left(32));
    let nan = f64::sqrt(-1.0);
    println!("{} {} {} {}", value(81.0) == 9.0, 3.0f64.hypot(4.0) == 5.0, nan != nan, (5.5 % 2.0) == 1.5);
}
"""

CASES = {
    "go": (GO, "", "8 15 0 32\n64 2018915346 49152\n129 9223372036854775808 42\n"
           "3421780262 367556721 0\n1438416925 1438416925\ntrue true true\ntrue true 64 4 true\n"),
    "rs": (RUST, "8 32 64\n64 2018915346 192\n129 9223372036854775808 42\ntrue true true true\n", ""),
}


def go_module(text):
    return compile_go_packages({"main": (("main.go", text),)}, target_triple="arm64-apple-darwin")


def test_only_referenced_go_members_need_the_runtime():
    unused = go_module('package main; import _ "math"; func main() {}')
    assert not getattr(unused, "requires_stdlib_runtime", False)
    constants = go_module('package main; import "math"; func main(){ const x = math.Pi; println(x>3) }')
    assert not getattr(constants, "requires_stdlib_runtime", False)
    used = go_module('package main; import . "math"; func main() { f := Sqrt; println(f(4)==2) }')
    assert used.requires_stdlib_runtime and "sqrt" in used.globals and "sin" not in used.globals
    assert "pcc_bits_ones" in go_module(GO).globals
    assert "pcc_bits_ones" in compile_rust(RUST).module.globals


@pytest.mark.parametrize("source", (
    'import "math"; func main(){ math.Sqrt("x") }',
    'import "math"; func main(){ math.Sqrt(1, 2) }',
    'import "math"; func main(){ math.NotAFunction() }',
    'import "hash/crc32"; func main(){ crc32.ChecksumIEEE("abc") }',
    'import "hash/crc32"; func main(){ crc32.ChecksumIEEE([]uint32{1}) }',
    'func Sqrt(x float64) float64; func main(){Sqrt(4)}',
))
def test_go_checks_declarations_and_argument_types(source):
    with pytest.raises(GoDiagnostic):
        go_module("package main; " + source)


@pytest.mark.parametrize("source", (
    "1u32.count_ones(1)", "3i64.rotate_left(1u64)", "1u8.swap_bytes::<u32>()",
    "f64::sqrt(4u32)", "f64::sqrt(1.0, 4.0)", "2.5f64 & 1.0", "1.0f64 << 4", "1.0.sqrt()",
))
def test_rust_rejects_wrong_methods_and_types(source):
    with pytest.raises(RustError):
        compile_rust("fn main(){ let value = " + source + "; }")


@pytest.mark.parametrize("source", ("fn f()->f64{0.5}", "fn f()->f64{-1e-3}"))
def test_rust_decimal_literals(source):
    assert "double" in compile_rust(source).ir_text


def test_rust_associated_function_respects_lexical_types():
    with pytest.raises(RustError):
        compile_rust("struct u8 { x: u32 } fn f()->u32{ u8::count_ones(7) }")
    source = "mod u8 { pub fn count_ones(x:u32)->u32{x} } fn f()->u32{u8::count_ones(7)}"
    assert "pcc_bits_ones" not in compile_rust(source).module.globals


def run(program):
    result = subprocess.run([str(program)], capture_output=True, timeout=20, text=True)
    return result.returncode, result.stdout, result.stderr


@pytest.mark.integration
@pytest.mark.parametrize("suffix", CASES)
def test_offline_library_program(suffix, tmp_path, pcc_runtime_archive, monkeypatch):
    text, stdout, stderr = CASES[suffix]
    source = tmp_path / ("main." + suffix)
    source.write_text(text)
    exe = tmp_path / ("a.exe" if os.name == "nt" else "a")
    monkeypatch.setenv("PATH", "")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    for key in ("GOROOT", "PCC_GO_LIBRARY", "PCC_RUST_LIBRARY", "GOMODCACHE", "CARGO_HOME"):
        monkeypatch.setenv(key, str(tmp_path / "missing"))
    assert cli_main([str(source), "-o", str(exe)]) == 0
    assert run(exe) == (0, stdout, stderr)


@pytest.mark.integration
@pytest.mark.parametrize("suffix", CASES)
def test_independent_toolchain_output(suffix, tmp_path):
    """The reference is independent of admission to the offline test."""
    text, stdout, stderr = CASES[suffix]
    tool = shutil.which("go" if suffix == "go" else "rustc")
    if not tool:
        pytest.skip("external reference toolchain unavailable")
    source = tmp_path / ("main." + suffix)
    source.write_text(text)
    exe = tmp_path / ("reference.exe" if os.name == "nt" else "reference")
    flags = ["build"] if suffix == "go" else ["--edition", "2021"]
    subprocess.run([tool, *flags, "-o", str(exe), str(source)], cwd=tmp_path, check=True, timeout=75,
                   env=dict(os.environ, GOTOOLCHAIN="local", GOPROXY="off", CGO_ENABLED="0"))
    assert run(exe) == (0, stdout, stderr)

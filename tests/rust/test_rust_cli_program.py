"""`pcc FILE.rs -o OUT`: a crate root with fn main through the CLI, run and compared.

Step 4 of "Command-line entry" in docs/multilanguage-roadmap.md. The Rust
Reference's main function (crates and source files) and std's println!/
eprintln! with positional, named and captured arguments of integer, bool and
&str Display values. The owned program is admitted without rustc, emitted and
linked by pcc alone; rustc (PCC_RUSTC, else `rustc`) is a labeled reference,
compared on exit status, stdout and stderr.
"""
import os
import shutil
import subprocess

import pytest

from pcc.driver.cli_core import cli_main
from pcc.driver.cli_rust_program import host_rust_target

HOST = host_rust_target()
UNAVAILABLE = None if HOST else "requires an arm64 Darwin or x86_64 Linux host for owned linking"
RUSTC = os.environ.get("PCC_RUSTC") or shutil.which("rustc")

PROGRAMS = {
    "values": ("fn add(a: i64, b: i64) -> i64 { a + b }\nfn main() {\n    let x = add(20, 22);\n"
               "    let ok = true;\n    let name = \"pcc\";\n    let small: u8 = 255;\n    let neg: i32 = -7;\n"
               "    println!(\"{x} {ok} {name} {small} {neg}\");\n    println!();\n    eprintln!(\"to stderr {x}\");\n}\n",
               0, "42 true pcc 255 -7\n\n", "to stderr 42\n"),
    "escaped-braces": ("fn main() {\n    let n = 3;\n    println!(\"{{n}} is {n}, {{}}\");\n}\n",
                       0, "{n} is 3, {}\n", ""),
    "integer-extremes": ("fn main() {\n    let a: u64 = 18446744073709551615;\n    let b: i64 = -9223372036854775807 - 1;\n"
                         "    let c: usize = 0;\n    let d: i32 = 2147483647;\n    println!(\"{a} {b} {c} {d}\");\n}\n",
                         0, "18446744073709551615 -9223372036854775808 0 2147483647\n", ""),
    "loop-lines": ("fn main() {\n    let mut i = 0u32;\n    while i < 3 {\n        println!(\"line {i}\");\n"
                   "        i += 1;\n    }\n}\n",
                   0, "line 0\nline 1\nline 2\n", ""),
    "empty-main": ("fn main() {}\n", 0, "", ""),
    # Every argument is evaluated once, in the order written, before anything is printed.
    "arguments": ("fn shown(n: i32) -> i32 { println!(\"made {}\", n); n * 2 }\nstruct P { x: i32, y: u8 }\nfn main() {\n"
                  "    let six = 6;\n    let p = P { x: -3, y: 200 };\n    let r = &p.x;\n    let word = \"text\";\n    let w = &word;\n"
                  "    println!(\"{}\", six * 7);\n    println!(\"{1}-{0}-{1} {}\", shown(1), shown(2));\n"
                  "    println!(\"{a} {six} {} {a}\", p.y, a = p.x);\n    println!(\"{} {} {}\", r, w, *r + 1);\n"
                  "    eprintln!(\"{}{}\", \"e\", !true);\n    println!(\"{} {}\", p.x, { let q = six + 1; q });\n}\n",
                  0, "42\nmade 1\nmade 2\n4-2-4 2\n-3 6 200 -3\n-3 text -2\n-3 7\n", "efalse\n"),
    "inferred-unsigned": ("fn take(v: u32) -> u32 { v }\nfn main() {\n    let n = 4000000000;\n"
                          "    let m = take(n);\n    println!(\"{n} {m}\");\n}\n",
                          0, "4000000000 4000000000\n", ""),
}


def build(tmp_path, name, text):
    source = tmp_path / (name + ".rs")
    source.write_text(text)
    output = tmp_path / name
    return cli_main([str(source), "-o", str(output)]), output


def run(binary):
    result = subprocess.run([str(binary)], capture_output=True, timeout=30)
    return result.returncode, result.stdout.decode(), result.stderr.decode()


@pytest.mark.xdist_group(name='rust-native-reference')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("name", sorted(PROGRAMS))
def test_owned_rust_program_runs_with_std_output_semantics(name, tmp_path):
    text, status, stdout, stderr = PROGRAMS[name]
    built, binary = build(tmp_path, name, text)
    assert built == 0
    assert run(binary) == (status, stdout, stderr)


@pytest.mark.xdist_group(name='rust-native-reference')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE or (
    None if RUSTC else "reference unrun: no rustc (PCC_RUSTC or rustc)"))
@pytest.mark.parametrize("name", sorted(PROGRAMS))
def test_owned_rust_program_matches_the_rustc_reference(name, tmp_path):
    text, status, stdout, stderr = PROGRAMS[name]
    built, binary = build(tmp_path, name, text)
    assert built == 0
    source = tmp_path / "reference.rs"
    source.write_text(text)
    subprocess.run([RUSTC, "--edition", "2021", "-o", str(tmp_path / "reference"), str(source)],
                   check=True, capture_output=True, timeout=180)
    assert run(binary) == run(tmp_path / "reference") == (status, stdout, stderr)


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("name,text,message", [
    ("nomain", "fn helper() -> u32 { 1 }\n", "declares no fn main"),
    ("char-display", "fn main() {\n    let c = 'x';\n    println!(\"{c}\");\n}\n", "only integer, bool and &str"),
    ("moved", "struct P { x: i32 }\nfn take(p: P) {}\nfn main() {\n    let p = P { x: 1 };\n    take(p);\n    println!(\"{}\", p.x);\n}\n", "moved"),
    ("type-error", "fn main() {\n    let x: u32 = true;\n    println!(\"{x}\");\n}\n", ""),
])
def test_rust_errors_fail_without_output(name, text, message, tmp_path, capsys):
    built, binary = build(tmp_path, name, text)
    assert built == 1 and not binary.exists()
    err = capsys.readouterr().err
    assert err.startswith("Error: ") and message in err

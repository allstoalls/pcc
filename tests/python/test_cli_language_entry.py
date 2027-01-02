"""Source program routes from docs/multilanguage-roadmap.md.

Exercise each CLI frontend with pcc0 and native pcc1. Other languages
must report the actual missing boundary before compilation begins.
"""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

from pcc.driver.cli_language_entry import (
    functional_language, is_go_program, is_java_program, is_rust_program,
    is_scala_program, pending_language_entry, pending_language_message,
)


@pytest.mark.parametrize("name", ["a.c", "a.cpp", "a.py", "a.rs", "a.go", "A.java", "a.javax", "rs", "a.scalar", "scala", "a.html", ""])
def test_languages_with_a_frontend_are_not_pending(name):
    assert pending_language_entry(name) is None and pending_language_message(name) == ""


@pytest.mark.parametrize("name", ["Main.scala", "dir/MAIN.SCALA"])
def test_scala_uses_the_program_entry(name):
    assert is_scala_program(name)
    assert pending_language_entry(name) is None


@pytest.mark.parametrize("name,language", [
    ("a.ts", "typescript"), ("a.tsx", "typescript"), ("a.js", "typescript"), ("a.cjs", "typescript"), ("a.mts", "typescript"), ("a.ss", "scheme"),
    ("a.scm", "scheme"), ("a.ml", "ocaml"), ("a.pl", "prolog"), ("A.HS", "haskell"),
])
def test_functional_inputs_select_only_the_named_frontend(name, language):
    assert functional_language(name) == language
    assert not functional_language(name + ".txt")
    assert not pending_language_message(name)


def test_ocaml_interface_is_not_an_implementation():
    assert not functional_language("x.mli")
    assert "interface declares a signature" in pending_language_message("x.mli")


@pytest.mark.parametrize("name,predicate", [
    ("x.go", is_go_program), ("X.GO", is_go_program), ("x.rs", is_rust_program), ("X.RS", is_rust_program),
    ("Main.java", is_java_program), ("MAIN.JAVA", is_java_program),
])
def test_program_routes_are_recognized_by_suffix(name, predicate):
    assert predicate(name) and not predicate(name + "x")


PCC1 = os.environ.get("PCC1")


# PCC1 names a native compiler built from this source.
PROGRAMS = {
    "Python": ("hello.py", "def f(n):\n    return n * 6\nprint(f(7))\n"),
    "C": ("hello.c", '#include <stdio.h>\nint main(void) { printf("%d\\n", 42); return 0; }\n'),
    "C++": ("hello.cpp", '#include <cstdio>\nint main() { std::printf("%d\\n", 42); return 0; }\n'),
    "Rust": ("hello.rs", 'fn main() { let x = 42; println!("{x}"); }\n'),
    "Go": ("hello.go", "package main\n\nfunc main() { println(42) }\n"),
    "Scala": ("Main.scala", "object Main { def main(args: Array[String]): Unit = { println(6 * 7) } }\n"),
    "TypeScript": ("hello.ts", "function f(x: number) { return x * 7; }\nconsole.log(f(6));\n"),
    "Scheme": ("hello.ss", "(define (f x) (* x 7))\n(display (f 6)) (newline)\n"),
    "OCaml": ("hello.ml", "let f x = x * 7\nlet () = print_int (f 6); print_newline ()\n"),
    "Prolog": ("hello.pl", "f(X, Y) :- Y is X * 7.\n:- initialization((f(6, N), write(N), nl)).\n"),
    "Haskell": ("Main.hs", "f :: Int -> Int\nf x = x * 7\nmain = print (f 6)\n"),
    "Java": ("Main.java", "public class Main { public static void main(String[] a) { System.out.println(42); } }\n"),
}


@pytest.mark.pcc_gate(env="PCC1")
@pytest.mark.parametrize("language", PROGRAMS)
def test_pcc1_compiles_and_runs_each_language(language, tmp_path):
    from scripts.verify_nolibpython import check_native_linkage

    name, text = PROGRAMS[language]
    source = tmp_path / name
    source.write_text(text)
    env = dict(os.environ, PATH=str(tmp_path), CC="/nonexistent", CXX="/nonexistent",
               PCC_HOST_PCC="/nonexistent", PCC_HOST_PYTHON="/nonexistent")
    for tag, driver in (("pcc0", [sys.executable, "-m", "pcc"]), ("pcc1", [PCC1])):
        binary = tmp_path / tag / ("out.exe" if os.name == "nt" else "out")
        binary.parent.mkdir()
        built = subprocess.run([*driver, str(source), "-o", str(binary)], env=env,
                               capture_output=True, text=True, timeout=600)
        assert built.returncode == 0, (tag, language, built.stderr)
        check_native_linkage(binary)
        ran = subprocess.run([str(binary)], env=env, capture_output=True, text=True, timeout=30)
        # Go's println writes to stderr. The other programs use stdout.
        expected = ("", "42\n") if language == "Go" else ("42\n", "")
        assert (ran.returncode, ran.stdout, ran.stderr) == (0, *expected), (tag, language, ran)

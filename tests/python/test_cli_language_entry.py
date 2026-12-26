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
    is_go_program, is_java_program, is_rust_program, pending_language_entry,
    pending_language_message,
)


@pytest.mark.parametrize("name", ["a.c", "a.cpp", "a.py", "a.rs", "a.go", "A.java", "a.javax", "rs", "a.scalar", "scala", "a.html", ""])
def test_languages_with_a_frontend_are_not_pending(name):
    assert pending_language_entry(name) is None and pending_language_message(name) == ""


@pytest.mark.parametrize("name", ["Main.scala", "dir/MAIN.SCALA"])
def test_scala_is_named_as_a_missing_frontend(name):
    assert pending_language_entry(name)[0] == "Scala"
    message = pending_language_message(name)
    assert message.startswith("Error: Scala source " + name + " ") and "no Scala frontend" in message


@pytest.mark.parametrize("name,language", [
    ("a.ts", "TypeScript"), ("a.tsx", "TypeScript"), ("a.ss", "Scheme"), ("a.ml", "OCaml"), ("a.mli", "OCaml"),
    ("a.pl", "Prolog"), ("A.HS", "Haskell"),
])
def test_the_other_listed_languages_are_named_as_out_of_reach(name, language):
    assert pending_language_entry(name)[0] == language
    assert "no command uses the " + language + " frontend yet" in pending_language_message(name)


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
    "Java": ("Main.java", "public class Main { public static void main(String[] a) { System.out.println(42); } }\n"),
}


@pytest.mark.pcc_gate(env="PCC1")
@pytest.mark.parametrize("language", PROGRAMS)
def test_pcc1_compiles_and_runs_each_language(language, tmp_path):
    from scripts.verify_nolibpython import check_native_linkage

    name, text = PROGRAMS[language]
    source = tmp_path / name
    source.write_text(text)
    env = dict(os.environ, PATH=str(tmp_path), CC="/nonexistent", CXX="/nonexistent")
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

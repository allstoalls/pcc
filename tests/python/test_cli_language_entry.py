"""The CLI's routes for C++, Go, Rust and Java sources (Command-line entry).

docs/multilanguage-roadmap.md, "Command-line entry": a language of the closed list
in docs/project-intent.md that has no frontend is pending;
Go, Rust and Java route to their program modules (run by
tests/go/test_go_cli_program.py, tests/rust/test_rust_cli_program.py,
tests/java/test_java_cli_program.py). Native pcc1 contains all four
frontends; its lane compiles and runs one program of each language.
"""
from __future__ import annotations

import os
import subprocess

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
def test_the_other_listed_languages_are_named_as_parsed_only(name, language):
    assert pending_language_entry(name)[0] == language
    assert "pcc parses " + language + " but does not compile it" in pending_language_message(name)


@pytest.mark.parametrize("name,predicate", [
    ("x.go", is_go_program), ("X.GO", is_go_program), ("x.rs", is_rust_program), ("X.RS", is_rust_program),
    ("Main.java", is_java_program), ("MAIN.JAVA", is_java_program),
])
def test_program_routes_are_recognized_by_suffix(name, predicate):
    assert predicate(name) and not predicate(name + "x")


PCC1 = os.environ.get("PCC1")


# Opt-in lane: PCC1 names a native pcc1 built from this source.
@pytest.mark.pcc_gate(env="PCC1")
@pytest.mark.parametrize("language,name,text", [
    ("C++", "hello.cpp", "#include <cstdio>\nint main() { std::printf(\"%d\\n\", 42); return 0; }\n"),
    ("Go", "hello.go", "package main\n\nfunc main() { println(42) }\n"),
    ("Rust", "hello.rs", "fn main() { let x = 42; println!(\"{x}\"); }\n"),
    ("Java", "Main.java", "public class Main { public static void main(String[] a) { System.out.println(42); } }\n"),
])
def test_pcc1_compiles_and_runs_each_language(language, name, text, tmp_path):
    source = tmp_path / name
    source.write_text(text)
    binary = tmp_path / "out"
    built = subprocess.run([PCC1, str(source), "-o", str(binary)],
                           capture_output=True, text=True, timeout=600)
    assert built.returncode == 0, (language, built.stderr)
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30)
    # Go's println writes to stderr; the others write to stdout.
    assert ran.returncode == 0 and (ran.stdout + ran.stderr) == "42\n", (language, ran)

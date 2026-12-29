"""One program of every source language for every target.

pcc has twelve source languages and five targets, and each pair is supported.
The program is compiled and linked for the target on any host. It also runs
where this host can run it: natively, or in a JavaScript engine for wasm64.
The runtime of a target is built on first use; CI builds it before this file.
"""
import subprocess

import pytest

from pcc.driver.cli_core import cli_main
from pcc.driver.cli_program_link import PROGRAM_TARGETS, WASM64, WINDOWS
from pcc.frontends.python.pipeline_targets import host_target_triple
from tests.go.test_go_managed_cli_program import SOURCE as MANAGED_GO
from tests.wasm64_host import UNAVAILABLE, run_script

pytestmark = pytest.mark.integration

# Source, standard output and standard error.
PROGRAMS = {
    "main.c": ("#include <stdio.h>\nint main(void) { printf(\"%d\\n\", 6 * 7); return 0; }\n", "42\n", ""),
    "main.cpp": ("#include <cstdio>\n#include <string>\nint main() { std::string text(\"4\"); text += '2'; "
                 "std::puts(text.c_str()); }\n", "42\n", ""),
    "main.py": ("print(sum(value for value in range(4, 10) if value != 9) + 12)\n", "42\n", ""),
    "main.go": ("package main\nfunc main() { println(6 * 7) }\n", "", "42\n"),
    # Slices that the managed runtime collects.
    "slices.go": (MANAGED_GO, "", "212\n"),
    "main.rs": ("fn main() { let six = 6; println!(\"{}\", six * 7); }\n", "42\n", ""),
    "Main.java": ("public class Main { int six = 6; public static void main(String[] args) "
                  "{ System.out.println(new Main().six * 7); } }\n", "42\n", ""),
    "Main.scala": ("object Main { def main(args: Array[String]): Unit = println(6 * 7) }\n", "42\n", ""),
    "main.ts": ("const six: number = 6;\nconsole.log(six * 7);\n", "42\n", ""),
    "main.scm": ("(display (* 6 7))\n(newline)\n", "42\n", ""),
    "main.ml": ("let () = print_int (6 * 7); print_newline ()\n", "42\n", ""),
    "main.pl": (":- initialization(main).\nmain :- X is 6 * 7, write(X), nl.\n", "42\n", ""),
    "Main.hs": ("main :: IO ()\nmain = print (6 * 7)\n", "42\n", ""),
}


def run_where_possible(program, target):
    """The finished process, or None where this host cannot run the target."""
    if target == WASM64:
        if UNAVAILABLE:
            pytest.fail(UNAVAILABLE)
        return run_script(program)
    if target == host_target_triple():
        return subprocess.run([str(program)], capture_output=True, text=True, timeout=60)
    assert program.stat().st_size > 0
    return None


@pytest.mark.parametrize("target", PROGRAM_TARGETS)
@pytest.mark.parametrize("name", PROGRAMS)
def test_program_of_a_language_for_a_target(name, target, tmp_path, capfd):
    text, output, errors = PROGRAMS[name]
    source = tmp_path / name
    source.write_text(text, encoding="utf-8")
    program = tmp_path / ("program" + {WASM64: ".mjs", WINDOWS: ".exe"}.get(target, ""))
    status = cli_main(["--target", target, str(source), "-o", str(program)])
    assert status == 0, capfd.readouterr().err[-3000:]
    ran = run_where_possible(program, target)
    if ran is not None:
        assert (ran.returncode, ran.stdout, ran.stderr) == (0, output, errors)


@pytest.mark.parametrize("target", PROGRAM_TARGETS)
def test_an_object_of_a_target_links_into_a_program(target, tmp_path, capfd):
    library, main, compiled = tmp_path / "library.c", tmp_path / "main.c", tmp_path / "library.o"
    library.write_text("int seen = 5;\nint twice(int number) { seen++; return number * 2; }\n")
    main.write_text("#include <stdio.h>\nextern int seen;\nint twice(int);\n"
                    "int main(void) { int result = twice(21); printf(\"%d %d\\n\", result, seen); return 3; }\n")
    program = tmp_path / ("program" + {WASM64: ".mjs", WINDOWS: ".exe"}.get(target, ""))
    assert cli_main(["--target", target, "--emit-obj", str(compiled), str(library)]) == 0, capfd.readouterr().err[-3000:]
    status = cli_main(["--target", target, str(main), "--link-arg", str(compiled), "-o", str(program)])
    assert status == 0, capfd.readouterr().err[-3000:]
    ran = run_where_possible(program, target)
    if ran is not None:
        assert (ran.returncode, ran.stdout, ran.stderr) == (3, "42 6\n", "")

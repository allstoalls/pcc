"""`pcc FILE.go -o OUT`: package main through the CLI, run and compared.

Step 3 of "Command-line entry" in docs/multilanguage-roadmap.md. The Go
specification's print/println and run-time panics (go.dev/ref/spec#Bootstrapping,
#Run_time_panics): output goes to standard error, a terminal panic exits 2.
The owned program is compiled, emitted and linked by pcc alone; the official
Go toolchain (PCC_GO_REFERENCE, else `go`) is a labeled reference, compared
on exit status, stdout and stderr (the first stderr line for panics, since Go
then prints a goroutine trace).
"""
import os
import shutil
import subprocess

import pytest

from pcc.driver.cli_core import cli_main
from pcc.driver.cli_go_program import host_go_target

HOST = host_go_target()
UNAVAILABLE = None if HOST else "requires an arm64 Darwin or x86_64 Linux host for owned linking"
REFERENCE = os.environ.get("PCC_GO_REFERENCE") or shutil.which("go")
APPLE_SHIFT_UNAVAILABLE = None if HOST.endswith("apple-darwin") else "the Apple arm64 shift boundary"

PROGRAMS = {
    "println-values": ("package main\n\nfunc add(a, b int) int { return a + b }\n\n"
                       "func main() {\n\tprintln(add(20, 22), true, \"ok\")\n\tprint(\"x\", -7, \"\\n\")\n}\n",
                       0, "42 true ok\nx-7\n"),
    "integer-extremes": ("package main\n\nfunc main() {\n\tvar a int64 = -9223372036854775808\n"
                         "\tvar b uint64 = 18446744073709551615\n\tprintln(a, b, int8(-1), uint8(255))\n}\n",
                         0, "-9223372036854775808 18446744073709551615 -1 255\n"),
    "empty-main": ("package main\n\nfunc main() {}\n", 0, ""),
    "divide-by-zero": ("package main\n\nfunc main() {\n\tvar d = 0\n\tprintln(10 / d)\n}\n",
                       2, "panic: runtime error: integer divide by zero\n"),
    "string-index": ("package main\n\nfunc main() {\n\ts := \"abc\"\n\ti := 5\n\tprintln(s[i])\n}\n",
                     2, "panic: runtime error: index out of range [5] with length 3\n"),
}
SIGNED_SHIFT = ("package main\n\nfunc f(n int) int { return 1 << n }\n\n"
                "func main() {\n\tprintln(f(3))\n\tprintln(f(-1))\n}\n")
# Collect the same source identities on every platform. Only Linux currently
# executes the dynamic signed-shift panic; Darwin's rejection remains a
# separately owned assertion below, not an omitted raw inventory row.
PROGRAMS["negative-shift"] = (SIGNED_SHIFT, 2, "8\npanic: runtime error: negative shift amount\n")
PROGRAM_CASES = [
    pytest.param(name, id=name, marks=pytest.mark.pcc_gate(
        unavailable=None if HOST.endswith("linux-gnu") else "negative shift panic execution requires Linux",
    )) if name == "negative-shift" else name
    for name in sorted(PROGRAMS)
]


def build(tmp_path, name, text):
    source = tmp_path / (name + ".go")
    source.write_text(text)
    output = tmp_path / name
    return cli_main([str(source), "-o", str(output)]), output


def run(binary):
    result = subprocess.run([str(binary)], capture_output=True, timeout=30)
    return result.returncode, result.stdout.decode(), result.stderr.decode()


def first_lines(text, count):
    return "".join(text.splitlines(keepends=True)[:count])


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("name", PROGRAM_CASES)
def test_owned_go_program_runs_with_go_output_semantics(name, tmp_path):
    text, status, stderr = PROGRAMS[name]
    built, binary = build(tmp_path, name, text)
    assert built == 0
    assert run(binary) == (status, "", stderr)


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE or (
    None if REFERENCE else "reference unrun: no Go toolchain (PCC_GO_REFERENCE or go)"))
@pytest.mark.parametrize("name", PROGRAM_CASES)
def test_owned_go_program_matches_the_go_reference(name, tmp_path):
    text, status, stderr = PROGRAMS[name]
    built, binary = build(tmp_path, name, text)
    assert built == 0
    reference_dir = tmp_path / "reference"
    reference_dir.mkdir()
    (reference_dir / "main.go").write_text(text)
    env = dict(os.environ, GOTOOLCHAIN="local", GOPROXY="off", GOSUMDB="off", GOWORK="off",
               GO111MODULE="off", CGO_ENABLED="0", GOCACHE=str(tmp_path / "gocache"))
    subprocess.run([REFERENCE, "build", "-o", str(reference_dir / "reference"), "main.go"],
                   cwd=reference_dir, env=env, check=True, capture_output=True, timeout=180)
    owned, reference = run(binary), run(reference_dir / "reference")
    assert owned[:2] == reference[:2] == (status, "")
    lines = stderr.count("\n")
    assert first_lines(owned[2], lines) == first_lines(reference[2], lines) == stderr


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_go_source_errors_and_missing_main_fail_without_output(tmp_path, capsys):
    built, binary = build(tmp_path, "nomain", "package main\n\nfunc helper() int { return 1 }\n")
    assert built == 1 and not binary.exists()
    assert "package main requires func main()" in capsys.readouterr().err
    built, binary = build(tmp_path, "typeerror", "package main\n\nfunc main() {\n\tvar x int = \"s\"\n\tprintln(x)\n}\n")
    assert built == 1 and not binary.exists()
    assert capsys.readouterr().err.startswith("Error: ")


@pytest.mark.pcc_gate(unavailable=APPLE_SHIFT_UNAVAILABLE)
def test_dynamic_signed_shift_panic_stays_explicit_on_apple_arm64(tmp_path, capsys):
    built, binary = build(tmp_path, "shift", SIGNED_SHIFT)
    assert built == 1 and not binary.exists()
    assert "go.unsupported.negative-shift-panic" in capsys.readouterr().err

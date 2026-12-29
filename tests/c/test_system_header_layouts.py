"""Structures that the operating system fills have its own layout.

One program prints sizes, offsets and constants, once over pcc's headers and
once over the system's.
"""
import re
import subprocess
from pathlib import Path

import pytest

from pcc.frontends.c.evaluator.c_evaluator import CEvaluator

HEADERS = Path(__file__).resolve().parents[2] / "utils/fake_libc_include"
FIELDS = {
    "struct termios": ("c_iflag", "c_oflag", "c_cflag", "c_lflag", "c_cc", "c_ispeed", "c_ospeed"),
    "struct passwd": ("pw_name", "pw_passwd", "pw_uid", "pw_gid", "pw_gecos", "pw_dir", "pw_shell"),
}
# Constants of Linux's kernel interface in termios.h that glibc hides.
CONSTANTS = r"^#\s*define\s+((?:V[A-Z]|I[A-Z]|O[A-Z]|C[A-Z]|B\d|E[CX]|T[CO]|P[AE]|NCCS|HUPCL|FLUSHO|NOFLSH)[A-Z0-9]*)\s+\S"


def _program(output):
    names = sorted(set(re.findall(CONSTANTS, (HEADERS / "termios.h").read_text(), re.MULTILINE)))
    assert {"ICANON", "VMIN", "TCSAFLUSH", "NCCS"} <= set(names)
    lines = ["#include <pwd.h>", "#include <stddef.h>", "#include <stdio.h>", "#include <termios.h>",
             "int main(void) {", f'    FILE *out = fopen("{output.as_posix()}", "w");', "    if (!out) return 1;"]
    for structure, fields in FIELDS.items():
        lines.append(f'    fprintf(out, "{structure} %d\\n", (int)sizeof({structure}));')
        lines += [f'    fprintf(out, "{structure}.{field} %d\\n", (int)offsetof({structure}, {field}));'
                  for field in fields]
    for name in names:
        lines += [f"#ifdef {name}", f'    fprintf(out, "{name} %lld\\n", (long long)({name}));', "#endif"]
    return "\n".join([*lines, "    return fclose(out) ? 2 : 42;", "}", ""])


@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_layouts_and_constants_are_the_systems(tmp_path):
    ours, theirs = tmp_path / "ours.txt", tmp_path / "theirs.txt"
    assert CEvaluator().evaluate(_program(ours), optimize=False) == 42
    source, binary = tmp_path / "reference.c", tmp_path / "reference"
    source.write_text("#define _GNU_SOURCE 1\n#define _DARWIN_C_SOURCE 1\n" + _program(theirs))
    subprocess.run(["cc", "-w", str(source), "-o", str(binary)], check=True, timeout=60)
    assert subprocess.run([str(binary)], timeout=30).returncode == 42
    expected = dict(line.rsplit(" ", 1) for line in theirs.read_text().splitlines())
    actual = dict(line.rsplit(" ", 1) for line in ours.read_text().splitlines())
    assert "ICANON" in actual and {name: expected.get(name) for name in actual} == actual

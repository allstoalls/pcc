"""Structures that the operating system fills have its own layout.

One program prints sizes, offsets and constants, once over pcc's headers and
once over the system's. The headers of pcc/include/common serve C and C++, so
the table of tests/cpp/test_cpp_network_headers.py holds for C as well.
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from pcc.frontends.c.preprocessor import preprocess
from tests.cpp.test_cpp_network_headers import DARWIN, FACT_HEADERS, FACTS, LINUX

HEADERS = Path(__file__).resolve().parents[2] / "pcc/include/c"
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


def facts(column):
    """The assertions of one platform, and a diagnostic for each name that it does not have."""
    lines = [FACT_HEADERS]
    for row in FACTS.replace("\n", " ").split(";")[:-1]:
        expression, values = (part.strip() for part in row.rsplit(" = ", 1))
        value = values.split()[column]
        if "::" in expression:
            record, field = re.fullmatch(r"sizeof\((\w+)::(\w+)\)", expression).groups()
            expression = f"sizeof(((struct {record} *)0)->{field})"
        expression = expression.replace("alignof(", "_Alignof(")
        if value != "-":
            lines.append(f'_Static_assert((long long)({expression}) == {value}LL, "{expression}");\n')
        elif expression.isidentifier():
            lines.append(f"#ifdef {expression}\n#error {expression} is not a name of this platform\n#endif\n")
    return "".join(lines)


def compile_for(source, target):
    evaluator = CEvaluator(backend="self", target_triple=target)
    units = evaluator.compile_translation_units(
        [TranslationUnit("headers.c", "headers.c", source)], use_system_cpp=False, use_compile_cache=False)
    return emit_owned_object(units[0][1], target)


@pytest.mark.parametrize("target", (DARWIN, *LINUX))
def test_c_mode_has_the_numbers_and_layouts_of_the_platform(target):
    source = facts(int(target != DARWIN)) + "int main(void) { return 42; }\n"
    assert compile_for(source, target)
    wrong = source.replace("offsetof(struct sockaddr_un, sun_path)) == 2LL", "offsetof(struct sockaddr_un, sun_path)) == 3LL")
    assert wrong != source
    with pytest.raises(Exception, match="sun_path"):
        compile_for(wrong, target)


@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_the_system_has_the_same_numbers_and_layouts(tmp_path):
    source = tmp_path / "reference.c"
    source.write_text("#define _GNU_SOURCE 1\n" + facts(int(sys.platform == "linux")))
    run = subprocess.run(["cc", "-std=gnu11", "-w", "-fsyntax-only", str(source)], capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr


@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_a_c_program_sends_over_local_and_internet_sockets():
    source = """
#include <arpa/inet.h>
#include <poll.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/uio.h>
#include <sys/un.h>
#include <unistd.h>
static int exchange(int family, struct sockaddr *address, socklen_t size) {
    int server = socket(family, SOCK_STREAM, 0), client = socket(family, SOCK_STREAM, 0), peer;
    char first[3] = {0}, second[4] = {0};
    struct iovec out[2] = {{"ab", 2}, {"cde", 3}}, in[2] = {{first, 2}, {second, 3}};
    struct pollfd ready = {server, POLLIN, 0};
    if (bind(server, address, size) || listen(server, 1) || getsockname(server, address, &size)) return 1;
    if (connect(client, address, size) || poll(&ready, 1, 5000) != 1 || ready.revents != POLLIN) return 2;
    peer = accept(server, 0, 0);
    if (writev(client, out, 2) != 5 || readv(peer, in, 2) != 5) return 3;
    close(peer); close(client); close(server);
    return strcmp(first, "ab") || strcmp(second, "cde") ? 4 : 0;
}
int main(void) {
    struct sockaddr_un local = {.sun_family = AF_UNIX};
    struct sockaddr_in internet = {.sin_family = AF_INET};
    char text[INET_ADDRSTRLEN];
    int result;
    strcpy(local.sun_path, "%s");
    if ((result = exchange(AF_UNIX, (struct sockaddr *)&local, sizeof local))) return result;
    unlink(local.sun_path);
    internet.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if ((result = exchange(AF_INET, (struct sockaddr *)&internet, sizeof internet))) return 10 + result;
    if (internet.sin_family != AF_INET || internet.sin_port == 0) return 20;
    return strcmp(inet_ntop(AF_INET, &internet.sin_addr, text, sizeof text), "127.0.0.1") ? 21 : 42;
}
"""
    # sun_path has 104 bytes, fewer than a path of tmp_path can need.
    with tempfile.TemporaryDirectory(prefix="pcc_c_", dir="/tmp") as folder:
        assert CEvaluator().evaluate(source % (folder + "/s"), optimize=False) == 42


@pytest.mark.parametrize("name", ("sys/sysctl.h", "TargetConditionals.h", "Availability.h"))
def test_headers_of_macos_are_not_found_for_linux(name):
    assert preprocess(f"#include <{name}>\n", target_triple=DARWIN)
    with pytest.raises(RuntimeError, match="header not found: " + name):
        preprocess(f"#include <{name}>\n", target_triple=LINUX[0])

"""OpenSSL C11 layouts, C11 6.5.2.1, 6.5.3.4 and 7.19."""

import platform
import subprocess
import sys

import pytest

from pcc.backend.macho_exec import link_executable
from pcc.backend.owned_object_emit import emit_owned_object
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator

SOURCE = r"""
#include <stddef.h>
#include <sys/param.h>
#include <sys/socket.h>
#include <errno.h>
#if defined(__APPLE__)
#include <Availability.h>
#include <syslog.h>
#include <netdb.h>
#include <termios.h>
_Static_assert(MSG_NOSIGNAL == 0x80000 && ENOSYS == 78, "Darwin ABI");
_Static_assert(ECHO == 8 && LOG_DAEMON == 24 && NI_MAXHOST == 1025, "system headers");
#elif defined(__linux__)
_Static_assert(MSG_NOSIGNAL == 0x4000 && ENOSYS == 38, "Linux ABI");
#endif

typedef struct { char tag; int number; } Entry;
static const Entry entries[] = {{0, 10}, {1, 20}, {2, 30}};
typedef struct {
    unsigned int index : 2;
    short ids[2 * (sizeof(entries) / sizeof(entries[0]))];
} Table;
typedef struct { int count; Entry inner; } Outer;
static const size_t number_offset = offsetof(Outer, inner.number);
int main(void) {
    Table t = {0};
    t.index = 2;
    const Entry *entry = &entries[t.index];
    return number_offset != 8 || sizeof(t.ids) != 12 || entry->number != 30;
}
"""


@pytest.mark.parametrize("target", [
    "arm64-apple-darwin", "x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu",
])
def test_owned_openssl_layout(tmp_path, monkeypatch, target):
    def forbidden(*args, **kwargs):
        raise AssertionError("unexpected external build tool")

    with monkeypatch.context() as owned:
        owned.setattr(subprocess, "Popen", forbidden)
        units = CEvaluator(backend="self", target_triple=target).compile_translation_units(
            [TranslationUnit("layout.c", "layout.c", SOURCE)],
            use_system_cpp=False, use_compile_cache=False, frontend_opt_level=0)
        obj = emit_owned_object(units[0][1], target)
        assert obj
        if target != "arm64-apple-darwin" or sys.platform != "darwin" or platform.machine() != "arm64":
            return
        program = tmp_path / "layout"
        program.write_bytes(link_executable([obj]))
        program.chmod(0o755)
    subprocess.run([program], check=True, timeout=10)

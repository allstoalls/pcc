"""Check the Linux C environment ABI against the owned process environment."""

import os
import platform
import subprocess
import sys

import pytest

from scripts.verify_nolibpython import check_native_linkage


@pytest.mark.integration
def test_linux_c_getenv_sees_startup_and_mutations(tmp_path, pcc_runtime_archive):
    if sys.platform != "linux" or platform.machine() != "x86_64":
        pytest.skip("requires an owned Linux x86-64 executable")
    source = tmp_path / "getenv.c"
    source.write_text(r'''
#include <stdlib.h>
#include <string.h>
extern long pcc_platform_setenv(const char *,const char *,long);
extern long pcc_platform_unsetenv(const char *);
int main(void) {
    const char *key = "PCC_C_ABI_FIXTURE";
    const char *value = getenv(key);
    if (!value || strcmp(value,"initial")) return 1;
    if (getenv("PCC_C_ABI_MISSING")) return 2;
    if (pcc_platform_setenv(key,"updated",1)) return 3;
    value = getenv(key);
    if (!value || strcmp(value,"updated")) return 4;
    if (pcc_platform_setenv(key,"",1)) return 5;
    value = getenv(key);
    if (!value || *value) return 6;
    if (pcc_platform_unsetenv(key)) return 7;
    return getenv(key) != 0 ? 8 : 0;
}
''')
    binary = tmp_path / "getenv"
    env = dict(os.environ, CC="/nonexistent", CXX="/nonexistent",
               PCC_NO_AUTO_PCC1="1", PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive))
    subprocess.run(
        [sys.executable, "-m", "pcc.tools.meson_cc", "c", "-O2", "-o", binary, source],
        env=env, check=True, capture_output=True, timeout=60,
    )
    assert check_native_linkage(binary) == []
    subprocess.run([binary], env={"PATH": "/nonexistent", "PCC_C_ABI_FIXTURE": "initial"},
                   check=True, timeout=10)

"""Verify native binary32 and x87 libm providers against GNU libc."""
import os
import platform
import shutil
import subprocess
import sys

import pytest

from scripts.verify_nolibpython import check_native_linkage


PROBE = r'''
#include <math.h>
#include <errno.h>
#include <stdint.h>
#include <string.h>

static uint32_t bits(float x) {
    uint32_t u;
    memcpy(&u, &x, sizeof u);
    return u;
}
static float make(uint32_t u) {
    float x;
    memcpy(&x, &u, sizeof x);
    return x;
}
static long double make_x87(uint64_t significand, uint16_t exponent) {
    unsigned char raw[16] = {0};
    long double x;
    memcpy(raw, &significand, sizeof significand);
    memcpy(raw + 8, &exponent, sizeof exponent);
    memcpy(&x, raw, sizeof x);
    return x;
}
static int negative_zero_extended(long double x) {
    unsigned char raw[16];
    memcpy(raw, &x, sizeof raw);
    return x == 0.0L && (raw[9] & 128) != 0;
}
int main(void) {
    /* Compile reference with -fno-builtin and call the owned externs on PCC. */
    volatile float zero = -0.0f, neg = -1.0f, frac = -3.25f;
    long double xzero = -0.0L, xneg = -1.0L;
    long double big = make_x87(0x8000000000000000ull, 0x5f3f);
    long double exact = make_x87(0x8000000000000002ull, 0x3fff);
    volatile float payload = make(0x7fc11223u), subnormal = make(1u);
    if (bits(copysignf(payload, neg)) != 0xffc11223u) return 1;
    if (bits(copysignf(subnormal, neg)) != 0x80000001u) return 2;
    if (floorf(frac) != -4.0f || bits(floorf(zero)) != 0x80000000u) return 3;
    if (bits(sqrtf(zero)) != 0x80000000u || bits(sqrtf(2.0f)) != 0x3fb504f3u) return 4;
    if (!negative_zero_extended(sqrtl(xzero)) || sqrtl(big) != make_x87(0x8000000000000000ull, 0x4f9f)) return 5;
    if (sqrtl(exact) != make_x87(0x8000000000000001ull, 0x3fff)) return 6;
    errno = 0;
    float badf = sqrtf(neg);
    if (badf == badf || errno != 33) return 7;
    errno = 0;
    long double badl = sqrtl(xneg);
    if (badl == badl || errno != 33) return 8;
    volatile float large = 0x1p125f;
    volatile float five_ulp = make(5u), two_ulp = make(2u);
    if (fmodf(large, 3.0f) != 2.0f) return 9;
    if (bits(fmodf(five_ulp, two_ulp)) != 1u) return 10;
    if (bits(fmodf(-4.0f, 2.0f)) != 0x80000000u) return 11;
    struct {
        float whole;
        unsigned int marker;
    } split = {0.0f, 0x55aa7711u};
    if (modff(-3.25f, &split.whole) != -0.25f || split.whole != -3.0f
        || split.marker != 0x55aa7711u) return 12;
    if (bits(modff(zero, &split.whole)) != 0x80000000u
        || bits(split.whole) != 0x80000000u) return 13;
    if (bits(modff(make(0xff800000u), &split.whole)) != 0x80000000u
        || bits(split.whole) != 0xff800000u) return 14;
    return 0;
}
'''


@pytest.mark.integration
def test_linux_width_math_static(tmp_path, pcc_runtime_archive):
    if not sys.platform.startswith("linux") or platform.machine() not in ("x86_64", "amd64"):
        pytest.skip("requires Linux x86-64's x87 long-double ABI")
    gcc = shutil.which("gcc")
    if not gcc:
        pytest.skip("requires an independent GNU libm oracle")
    source = tmp_path / "probe.c"
    source.write_text(PROBE)
    reference = tmp_path / "gcc"
    candidate = tmp_path / "pcc"
    subprocess.run([gcc, "-O2", "-fno-builtin", source, "-lm", "-o", reference],
                   check=True, capture_output=True, timeout=30)
    subprocess.run([reference], check=True, timeout=10)
    subprocess.run(
        [sys.executable, "-m", "pcc.tools.meson_cc", "c", "-O2", "-o", candidate, source],
        env=dict(os.environ, PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive),
                 CC="/nonexistent", CXX="/nonexistent", PCC_NO_AUTO_PCC1="1"),
        check=True, capture_output=True, timeout=40,
    )
    assert check_native_linkage(candidate) == []
    subprocess.run([candidate], env=dict(os.environ, PATH="/nonexistent"), check=True, timeout=10)

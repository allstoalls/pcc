"""Owned Linux C++ endian facts, including NumPy's unchanged consumer."""

from pathlib import Path

import pytest

from pcc.frontends.cpp.driver import preprocess_cpp


TARGET = "x86_64-unknown-linux-gnu"
NUMPY_INCLUDE = (Path(__file__).resolve().parents[2]
                 / "projects/numpy-2.4.4/numpy/_core/include/numpy")


@pytest.mark.parametrize("target", [TARGET, "aarch64-unknown-linux-gnu"])
def test_linux_endian_constants(target):
    source = """
#if !__has_include(<endian.h>)
#error missing owned endian.h
#endif
#include <endian.h>
#include <endian.h>
#if LITTLE_ENDIAN != 1234 || BIG_ENDIAN != 4321 || PDP_ENDIAN != 3412
#error incompatible byte-order constants
#endif
#if BYTE_ORDER != LITTLE_ENDIAN || __BYTE_ORDER != __BYTE_ORDER__
#error incompatible target byte order
#endif
int sentinel = BYTE_ORDER;
"""
    assert "int sentinel = 1234;" in preprocess_cpp(
        source, target_triple=target, line_markers=False)


@pytest.mark.parametrize(("target", "options"), [
    ("arm64-apple-darwin", []),
    ("x86_64-pc-windows-msvc", []),
    (TARGET, ["-nostdinc"]),
])
def test_linux_endian_default_does_not_leak(target, options):
    assert not preprocess_cpp("""
#if __has_include(<endian.h>)
#error foreign default header
#endif
""", target_triple=target, cpp_args=options, line_markers=False).strip()


def test_unmodified_numpy_header_uses_linux_endian_constants():
    source = """
#define NPY_HAVE_ENDIAN_H 1
#include <npy_endian.h>
#if NPY_LITTLE_ENDIAN != 1234 || NPY_BIG_ENDIAN != 4321
#error NumPy did not see Linux endian.h
#endif
int numpy_byte_order = NPY_BYTE_ORDER;
"""
    text = preprocess_cpp(source, target_triple=TARGET,
                          include_dirs=[str(NUMPY_INCLUDE)], line_markers=False)
    assert "int numpy_byte_order = 1234;" in text

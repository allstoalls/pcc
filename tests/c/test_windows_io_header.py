"""Target-owned Windows io.h declarations, not a CRT implementation."""
from pathlib import Path
import subprocess

import pytest

from pcc.backend.coff_x86_64 import parse_object
from pcc.backend.owned_object_emit import emit_owned_object
from pcc.frontends.c.evaluator.c_evaluator import _compile_preprocessed_translation_unit_artifact
from pcc.frontends.c.preprocessor import preprocess


ROOT = Path(__file__).resolve().parents[2]
TARGETS = ("x86_64-pc-windows-msvc", "x86_64-w64-windows-gnu")
ZLIB = ROOT / "projects/zlib-1.3.1"
CPP_ARGS = ["-DHAVE_UNISTD_H", "-DHAVE_STDARG_H", "-U__ARM_FEATURE_CRC32"]
PROBE = '''
#include "gzguts.h"
#include <io.h>
long long seek_probe(int fd, long long off, int whence) { return _lseeki64(fd, off, whence); }
int open_probe(const wchar_t *path, int flags) { return _wopen(path, flags, 0666); }
int io_probe(int fd, void *buffer, unsigned int n) { return _read(fd, buffer, n) + _write(fd, buffer, n) + _close(fd); }
int narrow_probe(const char *path, int flags) { return _open(path, flags, 0666); }
'''


@pytest.fixture(autouse=True)
def no_external_preprocessor_or_linker(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Windows io.h contract must use only owned source/object routes")
    monkeypatch.setattr(subprocess, "Popen", forbidden)


@pytest.mark.parametrize("target", TARGETS)
def test_windows_io_header_admits_original_zlib_source_and_exact_crt_widths(target):
    # The exact original Windows include and calls, not a rewritten zlib TU.
    gzguts = (ZLIB / "gzguts.h").read_text(encoding="utf-8")
    source = (ZLIB / "gzlib.c").read_text(encoding="utf-8")
    assert '#  include <io.h>' in gzguts
    assert '#  define LSEEK _lseeki64' in source and '_wopen(path, oflag, 0666)' in source
    kwargs = dict(base_dir=str(ZLIB), include_dirs=[str(ZLIB)], cpp_args=CPP_ARGS,
                  target_triple=target)
    full = preprocess(source, **kwargs)
    assert '_wopen(path, oflag, 0666)' in full
    assert '_lseeki64(state->fd, 0, 2)' in full
    text = preprocess(PROBE, **kwargs)
    ir = _compile_preprocessed_translation_unit_artifact(
        "windows_io_header_probe", text, target_triple=target,
    )["ir_text"]
    expected = {
        "_open": "declare i32 @_open(ptr, i32, ...)",
        "_wopen": "declare i32 @_wopen(ptr, i32, ...)",
        "_read": "declare i32 @_read(i32, ptr, i32)",
        "_write": "declare i32 @_write(i32, ptr, i32)",
        "_close": "declare i32 @_close(i32)",
        "_lseeki64": "declare i64 @_lseeki64(i32, i64, i32)",
    }
    for declaration in expected.values():
        assert ir.splitlines().count(declaration) == 1
    obj = parse_object(emit_owned_object(ir, target))
    assert {symbol.name for symbol in obj.symbols if symbol.section == 0} == set(expected)
    # No POSIX symbol replacement, no fake local CRT implementation. Actual
    # relocation rows continue to request the external Windows functions.
    assert {obj.symbols[row.symbol].name for section in obj.sections
            for row in section.relocations if obj.symbols[row.symbol].section == 0} == set(expected)


@pytest.mark.parametrize("target", ("x86_64-unknown-linux-gnu", "arm64-apple-darwin"))
def test_windows_io_header_rejects_nonwindows_target(target):
    with pytest.raises(RuntimeError, match="owned io.h declarations require a Windows target"):
        preprocess("#include <io.h>\n", target_triple=target)

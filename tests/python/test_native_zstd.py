"""Python 3.15 compression.zstd.compress and the Zstandard 1.x stable C API."""
from __future__ import annotations

import os
import subprocess
import sys

import pytest


PROGRAM = """
from compression.zstd import CompressionParameter, Strategy, compress

def exercise():
    level = CompressionParameter.compression_level
    strategy = CompressionParameter.strategy
    print(level.bounds(), strategy.bounds())
    options = {strategy: Strategy.btultra2, level: level.bounds()[1]}
    print(compress(b"").hex())
    print(compress(bytearray(b"abcd" * 23), options=options).hex())
    print(compress(b"hello", level=1).hex())
    for key, value in [(107, 1000), (100, 23), (32, 0)]:
        try:
            compress(b"abc", options={key: value})
        except ValueError as error:
            print(str(error))
    print(compress(b"compressed twice", options={201: 1}).hex())

exercise()
"""


def _codec_available():
    import ctypes

    if sys.platform not in ("darwin", "linux"):
        return False
    try:
        lib = ctypes.CDLL("libzstd.1.dylib" if sys.platform == "darwin" else "libzstd.so.1")
    except OSError:
        return False
    return hasattr(lib, "ZSTD_compress2")


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=_codec_available)
def test_native_zstd_frames_match_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    from compression import zstd as reference
    from scripts.verify_nolibpython import check_native_linkage

    source = tmp_path / "zstd_frames.py"
    source.write_text(PROGRAM)
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, check=True, timeout=10)
    binary = tmp_path / "zstd_frames"
    python_program_compiler(str(source), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive), ir_scaffold_mode="on")
    check_native_linkage(binary)
    actual = subprocess.run([str(binary)], env=dict(os.environ, PATH="/nonexistent"),
                            capture_output=True, timeout=10)
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, expected.stdout, b"")
    lines = actual.stdout.decode().splitlines()
    for line, payload in ((1, b""), (2, b"abcd" * 23), (3, b"hello"), (-1, b"compressed twice")):
        assert reference.decompress(bytes.fromhex(lines[line])) == payload

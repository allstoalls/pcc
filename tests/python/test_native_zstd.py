"""Python 3.15 compression.zstd.compress and the Zstandard 1.x stable C API."""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

from pcc.stdlib.compression import zstd


def test_parameter_numbers_and_option_order(monkeypatch):
    from compression import zstd as reference

    for cls in (reference.CompressionParameter, reference.Strategy):
        expected = {p.name: p.value for p in cls}
        assert {p.name: p.value for p in getattr(zstd, cls.__name__)} == expected
    monkeypatch.setattr(zstd, "_bounds", lambda k: reference.CompressionParameter(k).bounds())
    params = zstd.CompressionParameter
    assert zstd._checked_options(None, {
        params.strategy: zstd.Strategy.btultra2,
        params.compression_level: params.compression_level.bounds()[1],
    }) == [(107, 9), (100, 22)]


@pytest.mark.parametrize("kwargs", [
    {"level": "2"}, {"level": 23}, {"level": -131073}, {"level": 2**100},
    {"level": 0, "options": {}}, {"options": []}, {"options": {100: "3"}},
    {"options": {"key": 3}}, {"options": {107: 2**50}},
])
def test_compression_option_errors_match_cpython(monkeypatch, kwargs):
    from compression import zstd as reference

    monkeypatch.setattr(zstd, "_bounds", lambda k: reference.CompressionParameter(k).bounds())
    with pytest.raises((TypeError, ValueError, OverflowError)) as caught:
        reference.compress(b"sample", **kwargs)
    with pytest.raises(type(caught.value)) as observed:
        zstd.compress(b"sample", **kwargs)
    assert str(observed.value) == str(caught.value)


@pytest.mark.parametrize("fault", ["symbol", "scratch", "context", "parameter", "output", "encode", "copy"])
def test_compression_owners_retire_once_after_failure(monkeypatch, fault):
    live = []

    def acquire(key):
        if key == fault:
            return None
        live.append(key)
        return key

    def call(fn, result_type, types, args, result):
        if fn == "ZSTD_CCtx_setParameter" and fault == "parameter":
            raise ValueError("parameter")
        if fn == "ZSTD_compress2" and fault == "encode":
            raise ValueError("encode")

    def copy(data, size):
        assert fault == "copy"
        raise MemoryError("copy")

    def release(value):
        if value is not None:
            live.remove(value)

    def symbol(handle, name):
        return None if fault == "symbol" and name == "ZSTD_freeCCtx" else name

    bindings = {
        "_open_zstd": lambda: acquire("handle"), "dynamic_library_close": release,
        "cstr": lambda s: s, "dynamic_library_symbol": symbol,
        "null": lambda: None, "ptr_is_null": lambda v: v is None,
        "malloc": lambda n: acquire("scratch" if n == 8 else "output"), "free": release,
        "call_ptr0": lambda _: acquire("context"), "call_i64_ptr1": lambda fn, ctx: release(ctx),
        "call_c_abi": call, "load_i32": lambda p, i: 0, "load_i64": lambda p, i: 64,
        "_bytes_data": lambda data: data, "_bytes_new": copy,
    }
    for name, function in bindings.items():
        monkeypatch.setattr(zstd, name, function)
    with pytest.raises((ImportError, MemoryError, ValueError)):
        zstd.compress(b"test", options={107: 1})
    assert live == []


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

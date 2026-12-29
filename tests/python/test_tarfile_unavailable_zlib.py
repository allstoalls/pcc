"""A checksum-only zlib port must not prevent uncompressed tar reads."""

import gzip
import io
import tarfile
import zlib

import pytest

from pcc.stdlib import tarfile as port_tarfile
from tests.python.owned_regression_support import explicit_owned_runtime


def _archive_bytes():
    contents = io.BytesIO()
    with tarfile.open(fileobj=contents, mode="w") as archive:
        entry = tarfile.TarInfo("member.txt")
        payload = b"actual tar payload"
        entry.size = len(payload)
        archive.addfile(entry, io.BytesIO(payload))
    return contents.getvalue()


@pytest.fixture
def missing_codec(monkeypatch):
    raw = _archive_bytes()
    compressed = gzip.compress(raw)
    calls = []

    def unavailable(*args, **kwargs):
        calls.append("gzip")
        raise zlib.error("the zlib library is not available")

    # PCC's zlib module still imports and computes checksums when no provider
    # can be opened. Its version is then empty and the stream factory fails.
    monkeypatch.setattr(zlib, "ZLIB_RUNTIME_VERSION", "")
    monkeypatch.setattr(gzip, "GzipFile", unavailable)
    monkeypatch.setattr(zlib, "compressobj", unavailable)
    monkeypatch.setattr(zlib, "decompressobj", unavailable)
    return raw, compressed, calls


@pytest.mark.parametrize("mode", ("r", "r:*", "r|*"))
def test_plain_tar_does_not_require_an_available_gzip_codec(missing_codec, mode):
    raw, _compressed, calls = missing_codec
    stream = io.BytesIO(raw)
    with port_tarfile.open(fileobj=stream, mode=mode) as archive:
        entry = archive.next()
        assert entry.name == "member.txt"
        assert archive.extractfile(entry).read() == b"actual tar payload"
    assert not stream.closed
    assert not calls


@pytest.mark.parametrize("mode", ("r:gz", "r|gz", "w:gz", "w|gz"))
def test_explicit_gzip_mode_reports_unavailable_compression(missing_codec, mode):
    _raw, compressed, calls = missing_codec
    stream = io.BytesIO(compressed if mode.startswith("r") else b"")
    with pytest.raises(port_tarfile.CompressionError, match="zlib library is not available"):
        port_tarfile.open(fileobj=stream, mode=mode)
    assert not stream.closed
    assert not calls


def test_auto_detection_reports_missing_gzip_without_accepting_compressed_bytes(missing_codec):
    _raw, compressed, calls = missing_codec
    stream = io.BytesIO(compressed)
    with pytest.raises(port_tarfile.ReadError, match="zlib library is not available"):
        port_tarfile.open(fileobj=stream)
    assert stream.tell() == 0 and not stream.closed
    assert not calls


@pytest.mark.parametrize("mode", ("r", "r:gz", "r|gz"))
def test_available_gzip_codec_still_reads_compressed_tar(mode):
    stream = io.BytesIO(gzip.compress(_archive_bytes()))
    with port_tarfile.open(fileobj=stream, mode=mode) as archive:
        entry = archive.next()
        assert entry.name == "member.txt"
        assert archive.extractfile(entry).read() == b"actual tar payload"


@pytest.mark.integration
def test_native_tar_auto_detection_with_checksum_only_zlib(tmp_path, explicit_owned_runtime, monkeypatch):
    """Force the actual owned zlib port into its no-provider state."""
    import os
    from pathlib import Path

    from pcc.frontends.python.pipeline import compile_python
    from scripts.verify_nolibpython import linked_libraries
    from tests.python.process_timeout import run_process_group_timeout

    raw = tmp_path / "sample.tar"
    compressed = tmp_path / "sample.tar.gz"
    raw.write_bytes(_archive_bytes())
    compressed.write_bytes(gzip.compress(raw.read_bytes()))
    # Use the compiler's supported provider-root selection to replay the
    # actual zlib implementation, with exactly the library-open result
    # forced to NULL. No fake decompressor or modified runtime archive.
    stdlib = Path(port_tarfile.__file__).parent
    override = tmp_path / "provider" / "stdlib"
    override.mkdir(parents=True)
    (override / "__init__.py").write_bytes((stdlib / "__init__.py").read_bytes())
    original = (stdlib / "zlib.py").read_text(encoding="utf-8")
    lookup = next(line for line in original.splitlines() if line.startswith("_library = _open_library("))
    assert original.count(lookup) == 1
    (override / "zlib.py").write_text(original.replace(lookup, "_library = 0", 1), encoding="utf-8")
    monkeypatch.setenv("PCC_PY_STDLIB_ROOT", str(override))
    source = tmp_path / "probe.py"
    source.write_text('''
import sys
import zlib
import tarfile

assert zlib.ZLIB_RUNTIME_VERSION == ""
try:
    zlib.decompressobj()
except zlib.error as exc:
    assert str(exc) == "the zlib library is not available"
else:
    raise AssertionError("fault injection did not disable the provider")

with tarfile.open(sys.argv[1]) as archive:
    assert archive.getnames() == ["member.txt"]
    assert archive.extractfile("member.txt").read() == b"actual tar payload"
for mode in ("r:gz", "r|gz"):
    try:
        tarfile.open(sys.argv[2], mode=mode)
    except tarfile.CompressionError as exc:
        assert str(exc) == "the zlib library is not available"
    else:
        raise AssertionError("unavailable compressed mode unexpectedly opened")
try:
    tarfile.open(sys.argv[2])
except tarfile.ReadError as exc:
    assert "the zlib library is not available" in str(exc)
else:
    raise AssertionError("compressed bytes were accepted as plain tar")
print("plain tar ok; compressed input rejected")
''', encoding="utf-8")
    executable = tmp_path / "probe.exe"
    compile_python(str(source), str(executable), backend="self",
                   ir_scaffold_mode="on", runtime_archive=str(explicit_owned_runtime))
    assert not any("python" in name.lower() for name in linked_libraries(executable.read_bytes()))
    result = run_process_group_timeout(
        [str(executable), str(raw), str(compressed)], env=dict(os.environ), timeout=60,
    )
    assert (result.returncode, result.stdout, result.stderr) == (
        0, "plain tar ok; compressed input rejected\n", "",
    )

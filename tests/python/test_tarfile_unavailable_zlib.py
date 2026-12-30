"""A checksum-only zlib port must not prevent uncompressed tar reads."""

import gzip
import io
import tarfile
import zlib

import pytest

from pcc.stdlib import tarfile as port_tarfile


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

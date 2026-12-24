"""Compact receipt wire preserves every scalar and enforces its byte budget."""
import os
import pytest

from pcc.backend import self_backend_indexed_codec as codec
from pcc.backend.self_backend_parse import parse_self_backend_module


def test_compact_receipt_roundtrip_and_boundary(tmp_path):
    module = parse_self_backend_module(
        'target triple = "x86_64-unknown-linux-gnu"\n'
        'define i64 @example(i64 %arg) {\nentry:\n'
        ' %sum = add i64 %arg, 9223372036854775807\n ret i64 %sum\n}\n'
    )
    for f in module.functions:
        codec.get_indexed_function_kernel(f)
    raw = tmp_path / 'raw.pidx'
    compact = tmp_path / 'compact.pidx'
    codec.encode_indexed_module_file(str(raw), module)
    codec.encode_indexed_module_file(str(compact), module, max_bytes=raw.stat().st_size, compact=True)
    assert compact.stat().st_size < raw.stat().st_size
    decoded = codec.decode_indexed_module_file(str(compact), max_bytes=compact.stat().st_size)
    reconstructed = tmp_path / 'reconstructed.pidx'
    codec.encode_indexed_module_file(str(reconstructed), decoded)
    assert reconstructed.read_bytes() == raw.read_bytes()
    with pytest.raises(ValueError, match="size limit"):
        codec.encode_indexed_module_file(str(tmp_path / 'reject.pidx'), module,
                                         max_bytes=compact.stat().st_size - 1, compact=True)
    with pytest.raises(ValueError, match="size limit"):
        codec.decode_indexed_module_file(str(compact), max_bytes=compact.stat().st_size - 1)


def test_signed_arena_codec_boundaries():
    from pcc.backend.self_backend_value_arena import CompilerIntArena
    values = [-(1<<63), -2147483648, -65, -64, -1, 0, 63, 64, 2147483647, (1<<63)-1]
    a = CompilerIntArena(len(values))
    for value in values:
        a.append(value)
    raw = a.pack_sleb_bytes()
    assert len(raw) == a.sleb_size()
    b = CompilerIntArena(len(values))
    b.read_sleb_bytes(raw, len(values))
    assert b.diagnostic_values() == values
    for bad, count in [(b"\x80", 1), (b"\x80\x00", 1), (b"\x00\x00", 1)]:
        with pytest.raises(ValueError):
            CompilerIntArena(count).read_sleb_bytes(bad, count)


@pytest.mark.integration
def test_native_compact_arena_signed_roundtrip(tmp_path, python_program_compiler, pcc_runtime_archive):
    import subprocess
    from pathlib import Path
    from pcc.backend import self_backend_value_arena as arena_module

    source = tmp_path / "arena.py"
    binary = tmp_path / "arena"
    source.write_text(Path(arena_module.__file__).read_text().split(
        "class CompilerRecordSpanArena:", 1)[0] + """
a = CompilerIntArena(8)
assert a.uses_native_storage
a.append(-9223372036854775808)
a.append(-2147483648)
a.append(-65)
a.append(-1)
a.append(0)
a.append(64)
a.append(2147483647)
a.append(9223372036854775807)
raw = a.pack_sleb_bytes()
assert len(raw) == a.sleb_size()
b = CompilerIntArena(8)
b.read_sleb_bytes(raw, 8)
i = 0
while i < 8:
    assert a.get_unchecked(i) == b.get_unchecked(i)
    i += 1
a.close()
b.close()
print("compact-ok")
""")
    python_program_compiler(str(source), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(binary)], capture_output=True, timeout=10)
    assert (result.returncode, result.stdout) == (0, b"compact-ok" + os.linesep.encode()), result.stderr


def test_compact_inventory_and_payload_must_match(tmp_path):
    import json
    module = parse_self_backend_module(
        'target triple = "x86_64-unknown-linux-gnu"\n'
        'define i64 @f() {\nentry:\n ret i64 1\n}\n'
    )
    for f in module.functions:
        codec.get_indexed_function_kernel(f)
    valid = tmp_path / "valid.pidx"
    codec.encode_indexed_module_file(str(valid), module, max_bytes=2097152, compact=True)
    with valid.open("rb") as stream:
        magic = stream.readline()
        size = int(stream.readline())
        header = json.loads(stream.read(size))
        payload = stream.read()
    def check(header, payload):
        header = json.dumps(header).encode()
        dest = tmp_path / "incorrect.pidx"
        dest.write_bytes(magic + str(len(header)).encode() + b"\n" + header + payload)
        with pytest.raises(ValueError):
            codec.decode_indexed_module_file(str(dest), max_bytes=2097152)
    check(header, payload[:-1])
    check(header, payload + b"\0")
    header["functions"][0]["arenas"][0] = [0, 1]
    check(header, payload)


def _wire_parts(path):
    import json
    with path.open("rb") as stream:
        magic = stream.readline()
        size = int(stream.readline())
        return magic, json.loads(stream.read(size)), stream.read()


def _wire_bytes(magic, header, payload):
    import json
    raw = json.dumps(header, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return magic + str(len(raw)).encode("utf-8") + b"\n" + raw + payload


def _legacy_v4_from_complete_wire(path):
    """Independent fixture for the unchanged v4 contract, not v5 projection."""
    import struct
    magic, header, payload = _wire_parts(path)
    assert header["schema"] == "pcc.self-backend.indexed-module.v1"
    header["schema"] = "pcc.self-backend.indexed-module.v4"
    output = bytearray()
    offset = 0
    for function in header["functions"]:
        rows = []
        for _name, count in function["arenas"]:
            begin = len(output)
            for _ in range(count):
                value = struct.unpack_from("<q", payload, offset)[0]
                offset += 8
                while True:
                    byte = value & 127
                    value >>= 7
                    done = (value == 0 and byte & 64 == 0) or (value == -1 and byte & 64 != 0)
                    output.append(byte if done else byte | 128)
                    if done:
                        break
            rows.append([count, len(output) - begin])
        function["arenas"] = rows
    assert offset == len(payload)
    return _wire_bytes(magic, header, bytes(output))


def _projection_fixture():
    source = 'target triple = "aarch64-unknown-linux-gnu"\n'
    source += 'define i64 @many(i64 %arg) {\nentry:\n'
    value = "%arg"
    for i in range(80):
        dest = "%v" + str(i)
        source += " " + dest + " = add i64 " + value + ", " + str(i) + "\n"
        value = dest
    source += " ret i64 " + value + "\n}\n"
    module = parse_self_backend_module(source)
    for function in module.functions:
        codec.get_indexed_function_kernel(function)
    return module


def test_projected_compact_v5_exact_full_extent_and_legacy_v4(tmp_path):
    module = _projection_fixture()
    complete = tmp_path / "complete.pidx"
    old = tmp_path / "old-v4.pidx"
    projected = tmp_path / "projected-v5.pidx"
    codec.encode_indexed_module_file(str(complete), module)
    old.write_bytes(_legacy_v4_from_complete_wire(complete))
    index = next(i for i, field in enumerate(codec._ARENA_FIELDS) if field[0] == "value_scalars")
    old_size = old.stat().st_size
    # Old wire does not fit this exact cap; v5 keeps the same decoded data.
    with pytest.raises(ValueError, match="size limit"):
        codec.decode_indexed_module_file(str(old), max_bytes=old_size - 1)
    codec.encode_indexed_module_file(str(projected), module, max_bytes=old_size - 1, compact=True)
    _, legacy, legacy_payload = _wire_parts(old)
    _, current, current_payload = _wire_parts(projected)
    assert current["schema"] == "pcc.self-backend.indexed-module.v5"
    assert current["total_scalars"] == legacy["total_scalars"]
    omitted = 0
    assert codec._VALUE_SCALARS_WIRE_INDEX == index
    for old_function, new_function in zip(legacy["functions"], current["functions"]):
        old_count, old_bytes = old_function["arenas"][index]
        new_count, new_bytes = new_function["arenas"][index]
        assert old_count == new_count and old_count % 8 == 0
        assert old_bytes - new_bytes == 3 * (old_count // 8)
        omitted += old_bytes - new_bytes
    assert len(legacy_payload) - len(current_payload) == omitted > 0
    for path in (old, projected):
        decoded = codec.decode_indexed_module_file(str(path), max_bytes=path.stat().st_size)
        rebuilt = tmp_path / (path.stem + "-rebuilt.pidx")
        codec.encode_indexed_module_file(str(rebuilt), decoded)
        assert rebuilt.read_bytes() == complete.read_bytes()
    # The independent receipt reader recognizes v5 without widening its cap.
    from tests.python.indexed_receipt_support import codec_header
    assert codec_header(projected.read_bytes())["schema"] == current["schema"]


@pytest.mark.parametrize("lane", (2, 3, 5))
def test_projected_compact_does_not_omit_prepared_state(tmp_path, lane):
    module = _projection_fixture()
    kernel = codec.get_indexed_function_kernel(module.functions[0])
    assert kernel.value_scalars.get_unchecked(lane) == -1
    kernel.value_scalars.set_unchecked(lane, 0)
    path = tmp_path / "reject.pidx"
    with pytest.raises(ValueError, match="prepared value state"):
        codec.encode_indexed_module_file(str(path), module, max_bytes=2097152, compact=True)
    assert not path.exists()


def test_projected_compact_decoded_cap_and_extent_fail_closed(tmp_path):
    import copy
    module = _projection_fixture()
    path = tmp_path / "valid.pidx"
    codec.encode_indexed_module_file(str(path), module, max_bytes=2097152, compact=True)
    magic, header, payload = _wire_parts(path)
    index = codec._VALUE_SCALARS_WIRE_INDEX
    assert codec._COMPACT_DECODED_LIMIT == 16 * 1024 * 1024
    count, size = header["functions"][0]["arenas"][index]
    corruptions = [(count + 1, size), (count, count // 8 * 5 - 1),
                   (count, count // 8 * 5 * 10 + 1),
                   (codec._COMPACT_DECODED_LIMIT, size)]
    for bad_count, bad_size in corruptions:
        invalid = copy.deepcopy(header)
        invalid["functions"][0]["arenas"][index] = [bad_count, bad_size]
        invalid["total_scalars"] += bad_count - count
        dest = tmp_path / "invalid.pidx"
        dest.write_bytes(_wire_bytes(magic, invalid, payload))
        with pytest.raises(ValueError):
            codec.decode_indexed_module_file(str(dest), max_bytes=2097152)


def test_projected_writer_preserves_primary_and_closes_scratch_once(monkeypatch):
    from pcc.backend.self_backend_value_arena import CompilerIntArena
    arena = CompilerIntArena()
    arena.append4(1, 2, -1, -1)
    arena.append4(3, -1, 4, 1)
    attempts = []
    original = CompilerIntArena.close
    primary = ValueError("write failed")
    class Writer:
        def write(self, _):
            raise primary
    def failing_close(self):
        if self is arena:
            return original(self)
        attempts.append(self)
        raise RuntimeError("scratch retirement failed")
    try:
        with monkeypatch.context() as patch:
            patch.setattr(CompilerIntArena, "close", failing_close)
            with pytest.raises(ValueError) as caught:
                codec._write_projected_value_scalars(Writer(), arena)
            assert caught.value is primary
        assert len(attempts)==1
        assert not arena._closed
    finally:
        for scratch in attempts:original(scratch)
        original(arena)


@pytest.mark.parametrize("fail_append", (True, False))
def test_projected_reader_retires_each_private_owner_once(monkeypatch, fail_append):
    import io
    from pcc.backend.self_backend_value_arena import CompilerIntArena
    projected = CompilerIntArena()
    for scalar in (1,2,3,4,1):projected.append(scalar)
    raw=projected.pack_sleb_bytes()
    projected.close()
    owners=[];attempts=[]
    real_init=CompilerIntArena.__init__
    real_append=CompilerIntArena.append4
    real_close=CompilerIntArena.close
    primary=ValueError("reconstruction failed")
    close_failure=RuntimeError("scratch retirement failed")
    def init(self,*args,**kwargs):
        real_init(self,*args,**kwargs);owners.append(self)
    def append(self,*args):
        if fail_append and len(owners)>1 and self is owners[-1]:raise primary
        return real_append(self,*args)
    def close(self):
        attempts.append(self)
        if self is owners[0]:raise close_failure
        if fail_append:raise RuntimeError("full retirement failed")
        real_close(self)
    try:
        with monkeypatch.context() as patch:
            patch.setattr(CompilerIntArena,"__init__",init)
            patch.setattr(CompilerIntArena,"append4",append)
            patch.setattr(CompilerIntArena,"close",close)
            with pytest.raises((ValueError,RuntimeError)) as caught:
                codec._read_projected_value_scalars(io.BytesIO(raw),8,len(raw))
            assert caught.value is (primary if fail_append else close_failure)
        assert len(owners)==2
        assert all(sum(a is owner for a in attempts)==1 for owner in owners)
    finally:
        for owner in owners:real_close(owner)


def test_packed_header_overflow_preserves_complete_wire_and_hard_limit(tmp_path):
    from tests.python.indexed_receipt_support import codec_header
    module = _projection_fixture()
    full = tmp_path / 'full.pidx'
    v5 = tmp_path / 'v5.pidx'
    v6 = tmp_path / 'v6.pidx'
    codec.encode_indexed_module_file(str(full), module)
    codec.encode_indexed_module_file(str(v5), module, max_bytes=full.stat().st_size, compact=True)
    old_cap = v5.stat().st_size - 1
    codec.encode_indexed_module_file(str(v6), module, max_bytes=old_cap, compact=True,
                                     pack_header_on_overflow=True)
    raw = v6.read_bytes()
    envelope = codec_header(raw)
    assert envelope['schema'] == 'pcc.self-backend.indexed-module.v6'
    assert len(raw) <= old_cap and envelope['packed_header_bytes'] < envelope['raw_header_bytes']
    decoded = codec.decode_indexed_module_file(str(v6), max_bytes=len(raw))
    rebuilt = tmp_path / 'rebuilt.pidx'
    codec.encode_indexed_module_file(str(rebuilt), decoded)
    assert rebuilt.read_bytes() == full.read_bytes()
    with pytest.raises(ValueError, match='size limit'):
        codec.encode_indexed_module_file(str(tmp_path / 'reject.pidx'), module,
                                         max_bytes=len(raw)-1, compact=True,
                                         pack_header_on_overflow=True)
    with pytest.raises(ValueError, match='size limit'):
        codec.decode_indexed_module_file(str(v6), max_bytes=len(raw)-1)
    magic, outer, payload = _wire_parts(v6)
    for key, value in [('raw_header_bytes', codec._COMPACT_DECODED_LIMIT+1),
                       ('packed_header_bytes', outer['packed_header_bytes']+1),
                       ('triple', 'aarch64-apple-darwin')]:
        changed = dict(outer)
        changed[key] = value
        path = tmp_path / 'invalid.pidx'
        path.write_bytes(_wire_bytes(magic, changed, payload))
        with pytest.raises(ValueError):
            codec.decode_indexed_module_file(str(path), max_bytes=old_cap)


def test_packed_header_random_exact_and_invalid_extents():
    import random
    from pcc.backend.indexed_header_pack import pack_indexed_header, unpack_indexed_header
    rng = random.Random(5482)
    for data in [b'', b'a', b'a'*1000, bytes(range(256))*800,
                 b'"sample_name": "value"\n'*4000,
                 *[rng.randbytes(rng.randrange(1000)) for _ in range(30)]]:
        packed = pack_indexed_header(data)
        assert unpack_indexed_header(packed, len(data), 1000000) == data
        if data:
            with pytest.raises(ValueError):
                unpack_indexed_header(packed, len(data)-1, 1000000)
    for bad in [b'\x00', b'\x80\x00\x00', b'\x80\x01\x00', b'\xff\x01']:
        with pytest.raises(ValueError):
            unpack_indexed_header(bad, 200, 1000)
    with pytest.raises(ValueError):
        unpack_indexed_header(b'', 1001, 1000)


@pytest.mark.integration
@pytest.mark.parametrize('python_program_compiler', ('pcc0',), indirect=True)
def test_packed_indexed_header_owned_native_roundtrip(tmp_path, python_program_compiler, pcc_runtime_archive):
    import subprocess
    from pathlib import Path
    from pcc.backend import indexed_header_pack

    # Real JSON header pattern with repeated blocks and a long incompressible
    # boundary. This catches native bytearray growth/rebinding and ensures
    # exact bytes from the same deterministic compressor, not merely size.
    raw = (b'{"value_names":["%root","%next"],"block_names":["entry","ret"]},' * 5000
           + bytes(range(256)) * 400)
    original = tmp_path / 'header.raw'
    expected = tmp_path / 'header.packed'
    original.write_bytes(raw)
    expected.write_bytes(indexed_header_pack.pack_indexed_header(raw))
    source = tmp_path / 'packed_header_native.py'
    binary = tmp_path / 'packed_header_native.out'
    # This is a source-module witness, not a program importing compiler
    # internals. Keep the compiler-module import restriction intact.
    source.write_text(Path(indexed_header_pack.__file__).read_text() + '''
import sys

def main() -> int:
    with open(sys.argv[1], "rb") as reader:
        raw = reader.read()
    with open(sys.argv[2], "rb") as reader:
        expected = reader.read()
    packed = pack_indexed_header(raw)
    if packed != expected or unpack_indexed_header(packed, len(raw), 16777216) != raw:
        return 1
    print("PACKED_HEADER_OK")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
''')
    python_program_compiler(str(source), str(binary), backend='self',
                            runtime_archive=str(pcc_runtime_archive), ir_scaffold_mode='on')
    completed = subprocess.run([str(binary), str(original), str(expected)], capture_output=True,
                               timeout=60, check=True)
    assert completed.stdout == b'PACKED_HEADER_OK' + os.linesep.encode() and not completed.stderr

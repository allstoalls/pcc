"""Native file-object readline()/seek()/tell()/flush() lowering.

S-P0-SELF-FILE-READLINE-SEEK-TELL: the no-libpython file object grows the
CPython positioning/line surface. IR-shape tests prove the calls lower to
the py_file_* runtime helpers (no cpy fallback); the round-trip tests
compile natively and diff the native binary's stdout
against real python3 running the same source.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import textwrap
from pathlib import Path


_REPO_ROOT = Path(__file__).absolute().parents[2]
_BUILD = _REPO_ROOT / "build"
_BUILD.mkdir(parents=True, exist_ok=True)


def _compile_to_ll(source: str, name: str, *, mode: str) -> str:
    from pcc.frontends.python.pipeline import compile_python

    src = _BUILD / f"{name}.py"
    out = _BUILD / f"{name}.ll"
    src.write_text(source, encoding="utf-8")
    compile_python(
        str(src),
        str(out),
        emit_llvm_only=True,
        ir_scaffold_mode=mode,
    )
    return out.read_text(encoding="utf-8")


def _function_body(ir_text: str, fn_name_suffix: str) -> str | None:
    pattern = re.compile(
        r"define\s+[^\n]*?@[A-Za-z0-9_]*"
        + re.escape(fn_name_suffix)
        + r"\s*\([^)]*\)[^{]*\{(.+?)\n\}",
        re.DOTALL,
    )
    m = pattern.search(ir_text)
    return m.group(1) if m else None


def test_readline_seek_tell_flush_use_native_file_runtime():
    program = textwrap.dedent(
        """
        def f(path: str):
            fh = open(path, "r")
            line = fh.readline()
            pos = fh.tell()
            fh.seek(0)
            fh.seek(0, 2)
            fh.flush()
            fh.close()
            return line
        """
    )
    ir = _compile_to_ll(program, "native_file_readline_ir", mode="on")
    body = _function_body(ir, "f")
    assert body is not None
    assert "@py_file_open" in body, body
    assert "@py_file_readline" in body, body
    assert "@py_file_tell" in body, body
    assert "@py_file_seek" in body, body
    assert "@py_file_flush" in body, body
    assert "@py_file_close" in body, body
    assert "cpy.builtin.open" not in body, body
    assert "cpy.fn.readline" not in body, body
    assert "cpy.fn.seek" not in body, body
    assert "cpy.fn.tell" not in body, body
    assert "cpy.fn.flush" not in body, body


def _run_native_vs_python3(tmp_path, program: str, name: str) -> None:
    """Compile no-libpython, run, and diff against real python3."""
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / f"{name}.py"
    exe = tmp_path / f"{name}.out"
    src.write_text(program)
    compile_python(
        str(src),
        str(exe),
        ir_scaffold_mode="on",
    )
    native = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert native.returncode == 0, native.stderr

    python3 = shutil.which("python3")
    assert python3 is not None, "python3 oracle not found on PATH"
    ref = subprocess.run(
        [python3, str(src)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert ref.returncode == 0, ref.stderr
    assert native.stdout == ref.stdout


def test_native_file_readline_seek_tell_round_trip(tmp_path):
    data = tmp_path / "native-file-lines.txt"
    program = textwrap.dedent(
        f"""
        PATH = {str(data)!r}

        def main() -> None:
            f = open(PATH, "w")
            f.write("ab\\ncd\\n")
            f.flush()
            f.close()
            g = open(PATH, "r")
            print(g.readline())
            print(g.tell())
            print(g.seek(0))
            print(g.readline())
            print(g.readline(1))
            print(g.seek(0, 2))
            print(g.readline())
            print(g.seek(2, 0))
            print(g.readline())
            g.close()

        if __name__ == "__main__":
            main()
        """
    ).lstrip()
    _run_native_vs_python3(tmp_path, program, "native_file_readline_rt")


def test_native_file_readline_binary_round_trip(tmp_path):
    data = tmp_path / "native-file-bin.txt"
    program = textwrap.dedent(
        f"""
        PATH = {str(data)!r}

        def main() -> None:
            f = open(PATH, "w")
            f.write("ab\\ncd\\n")
            f.close()
            h = open(PATH, "rb")
            line = h.readline()
            print(len(line))
            print(h.tell())
            print(h.seek(1, 1))
            rest = h.readline()
            print(len(rest))
            print(h.tell())
            h.close()

        if __name__ == "__main__":
            main()
        """
    ).lstrip()
    _run_native_vs_python3(tmp_path, program, "native_file_readline_bin_rt")


def test_native_file_binary_write_preserves_bytes_like_payloads(tmp_path):
    data = tmp_path / "native-file-write.bin"
    program = textwrap.dedent(
        f"""
        PATH = {str(data)!r}

        def main() -> None:
            first = b"\\x00\\xffPCC"
            second = bytearray(b"\\x01\\x02")
            third = memoryview(b"\\x03\\x04")
            with open(PATH, "wb") as stream:
                print(stream.write(first))
                print(stream.write(second))
                print(stream.write(third))
            with open(PATH, "rb") as stream:
                payload = stream.read()
            print(len(payload))
            print(payload.hex())

        if __name__ == "__main__":
            main()
        """
    ).lstrip()
    _run_native_vs_python3(tmp_path, program, "native_file_binary_write_rt")


def test_native_file_iteration_round_trip(tmp_path):
    data = tmp_path / "native-file-iteration.txt"
    program = textwrap.dedent(
        f"""
        PATH = {str(data)!r}

        def main() -> None:
            f = open(PATH, "w")
            f.write("alpha\\n\\nomega")
            f.close()

            text_file = open(PATH, "r")
            print(iter(text_file) is text_file)
            for line in text_file:
                print("text", len(line))
            print(text_file.readline() == "")
            text_file.close()

            binary_file = open(PATH, "rb")
            print(iter(binary_file) is binary_file)
            for line in binary_file:
                print("binary", len(line))
            print(binary_file.readline() == b"")
            binary_file.close()

        if __name__ == "__main__":
            main()
        """
    ).lstrip()
    _run_native_vs_python3(tmp_path, program, "native_file_iteration_rt")


def test_native_file_closed_raises_valueerror_round_trip(tmp_path):
    data = tmp_path / "native-file-closed.txt"
    program = textwrap.dedent(
        f"""
        PATH = {str(data)!r}

        def main() -> None:
            f = open(PATH, "w")
            f.write("ab\\n")
            f.close()
            g = open(PATH, "r")
            g.close()
            try:
                g.readline()
                print("readline: no error")
            except ValueError as e:
                print("readline ValueError:", e)
            try:
                g.tell()
                print("tell: no error")
            except ValueError as e:
                print("tell ValueError:", e)
            try:
                g.seek(0)
                print("seek: no error")
            except ValueError as e:
                print("seek ValueError:", e)
            try:
                g.flush()
                print("flush: no error")
            except ValueError as e:
                print("flush ValueError:", e)

        if __name__ == "__main__":
            main()
        """
    ).lstrip()
    _run_native_vs_python3(tmp_path, program, "native_file_closed_rt")


def _affine_read_model(payload, *, origin=19, final=1, codec=0, pending_cr=0):
    """Execute the real FILE chunk/read bodies over the existing raw ABI model.

    The decoder stand-in supplies only the valid prefix and an empty span
    list. It deliberately counts decoder calls; native decoder semantics are
    covered by the ordinary codec/file parity tests, not this model.
    """
    import codecs
    from tests.python.test_owned_fdopen_provider import FileRuntime

    runtime = FileRuntime()
    ns = runtime.ns
    file = runtime.alloc(64)
    state = runtime.alloc(ns["_FILE_STATE_SIZE"])
    raw = runtime.alloc(len(payload))
    raw.memory.data[:] = payload
    runtime.write(file, 32, 256 | (codec << 10))
    runtime.write(file, 40, state)
    runtime.memset(state, 0, ns["_FILE_STATE_SIZE"])
    runtime.write(state, ns["_FILE_RAW_OFFSET"], origin + len(payload))
    runtime.write(state, ns["_FILE_LOGICAL_OFFSET"], origin)
    runtime.write(state, ns["_FILE_PENDING_CR"], pending_cr)
    runtime.write(state, ns["_FILE_CR_OFFSET"], origin)
    calls = []

    def decode(data, count, encoding, errors, is_final, result, spans):
        calls.append((count, encoding, is_final))
        decoder = codecs.getincrementaldecoder(("utf-8", "ascii", "latin-1", "utf-16-le", "utf-16-be")[encoding])()
        try:
            decoded = decoder.decode(runtime.raw_count(data, count), final=bool(is_final))
            text = decoded.encode("utf-8")
        except UnicodeError:
            return -1
        tail, _ = decoder.getstate()
        out = runtime.alloc(len(text) + 1)
        out.memory.data[:len(text)] = text
        runtime.write(result, 0, out)
        runtime.write(result, 8, len(text))
        runtime.write(result, 16, count - len(tail))
        if encoding in (3, 4):
            records = runtime.alloc(len(decoded) * ns["_TEXT_SPAN_BYTES"])
            output_position = raw_position = 0
            for index, char in enumerate(decoded):
                output_width = len(char.encode("utf-8"))
                raw_position += len(char.encode("utf-16-le" if encoding == 3 else "utf-16-be"))
                base = index * ns["_TEXT_SPAN_BYTES"]
                runtime.write(records, base + ns["_TEXT_SPAN_OUT_START"], output_position)
                runtime.write(records, base + ns["_TEXT_SPAN_OUT_LENGTH"], output_width)
                runtime.write(records, base + ns["_TEXT_SPAN_RAW_END"], raw_position)
                output_position += output_width
            runtime.write(spans, ns["_TEXT_SPANS_RECORDS"], records)
            runtime.write(spans, ns["_TEXT_SPANS_COUNT"], len(decoded))
        return 0

    original_load32 = ns["load_i32"]

    def load32(pointer, offset):
        if pointer.memory is raw.memory:
            assert offset >= 0 and offset + 4 <= len(payload)
            return int.from_bytes(runtime.raw_count(runtime.ptr_add(pointer, offset), 4), "little", signed=True)
        return original_load32(pointer, offset)

    ns.update(
        load_i32=load32,
        py_text_decode_buffer_spans=decode,
        _file_open_for=lambda value, message: value,
        py_str_new=lambda data, count: runtime.raw_count(data, count),
        _file_error=lambda kind, message: -1,
    )
    rc = ns["_file_decode_chunk"](file, state, raw, len(payload), origin, final)
    return runtime, ns, file, state, raw, calls, rc


def test_file_affine_ascii_adopts_raw_without_decoder_or_map():
    data = b"A\x00B\n" * 37 + b"end"
    rt, ns, file, state, raw, calls, rc = _affine_read_model(data, codec=2)
    assert rc == len(data)
    assert calls == []
    assert rt.read(state, ns["_FILE_DECODED"]) is raw
    assert rt.read(state, ns["_FILE_MAP"]) is None
    assert not raw.memory.freed
    assert rt.read(state, ns["_FILE_TAIL_LENGTH"]) == 0
    read = ns["_file_read_body"]
    assert read(file, 0, 0) == b""
    assert read(file, -1, 1) == b"A\x00B\n"
    assert rt.read(state, ns["_FILE_LOGICAL_OFFSET"]) == 23
    assert read(file, 2, 0) == b"A\x00"
    assert rt.read(state, ns["_FILE_LOGICAL_OFFSET"]) == 25
    assert read(file, -1, 0) == data[6:]
    assert rt.read(state, ns["_FILE_LOGICAL_OFFSET"]) == 19 + len(data)
    assert read(file, -1, 0) == b""
    ns["_file_clear_decoder"](file)
    assert raw.memory.freed


def test_file_affine_utf8_valid_prefix_preserves_tail_and_cookie():
    data = b"a\xe2\x82\xacb\xe2\x82"
    rt, ns, file, state, raw, calls, rc = _affine_read_model(data, final=0)
    assert rc == 5 and len(calls) == 1
    assert rt.read(state, ns["_FILE_DECODED"]) is raw
    assert rt.read(state, ns["_FILE_MAP"]) is None
    assert rt.read(state, ns["_FILE_TAIL_LENGTH"]) == 2
    assert rt.raw_count(rt.ptr_add(state, ns["_FILE_TAIL"]), 2) == b"\xe2\x82"
    assert ns["_file_read_body"](file, 2, 0) == b"a\xe2\x82\xac"
    assert rt.read(state, ns["_FILE_LOGICAL_OFFSET"]) == 23
    assert ns["_file_read_body"](file, 1, 0) == b"b"
    assert rt.read(state, ns["_FILE_LOGICAL_OFFSET"]) == 24
    assert rt.read(state, ns["_FILE_RAW_OFFSET"]) == 26


def test_file_affine_map_fallback_cr_encoding_and_decode_error():
    for data, codec, pending, expected in (
        (b"a\r\nb", 0, 0, b"a\nb"),
        (b"\nb", 0, 1, b"\nb"),
        (b"\xe9b", 2, 0, b"\xc3\xa9b"),
        (b"a\x00b\x00", 3, 0, b"ab"),
    ):
        rt, ns, file, state, raw, calls, rc = _affine_read_model(data, codec=codec, pending_cr=pending)
        assert rc == len(expected) and len(calls) == 1
        assert rt.read(state, ns["_FILE_MAP"]) is not None
        assert raw.memory.freed
        assert ns["_file_read_body"](file, -1, 0) == expected
        assert rt.read(state, ns["_FILE_LOGICAL_OFFSET"]) == 19 + len(data)
    rt, ns, file, state, raw, calls, rc = _affine_read_model(b"\xff", codec=0)
    assert rc == -1 and len(calls) == 1 and raw.memory.freed
    assert rt.read(state, ns["_FILE_LOGICAL_OFFSET"]) == 19


def test_file_affine_read_all_result_allocation_failure_cursor():
    data = b"a" * 127 + b"\xe2\x82\xac" + b"b" * 200
    rt, ns, file, state, raw, calls, rc = _affine_read_model(data)
    assert rc == len(data)
    assert rt.read(state, ns["_FILE_MAP"]) is None
    old = ns["realloc"]
    requested = []

    def fail_second(buffer, size):
        requested.append(size)
        return None if len(requested) == 2 else old(buffer, size)

    ns["realloc"] = fail_second
    assert ns["_file_read_body"](file, -1, 0) is None
    assert requested == [128, 256]
    assert rt.read(state, ns["_FILE_POSITION"]) == 127
    assert rt.read(state, ns["_FILE_LOGICAL_OFFSET"]) == 19 + 127
    ns["realloc"] = old
    assert ns["_file_read_body"](file, -1, 0) == data[127:]
    assert rt.read(state, ns["_FILE_LOGICAL_OFFSET"]) == 19 + len(data)


def test_file_affine_word_scan_exact_masks_and_bounds():
    # Exercise the actual word helper, with every possible byte at every
    # lane, both byte orders, and tail lengths that must not over-read.
    rt, ns, file, state, raw, calls, rc = _affine_read_model(b"")
    scan = ns["_file_raw_text_kind"]
    for byte_order in ("little", "big"):
        for length in range(9):
            raw = rt.alloc(length)
            for position in range(length):
                for byte in range(256):
                    raw.memory.data[:] = b"a" * length
                    raw.memory.data[position] = byte

                    def load32(pointer, offset):
                        assert offset >= 0 and offset + 4 <= length
                        return int.from_bytes(rt.raw_count(rt.ptr_add(pointer, offset), 4), byte_order, signed=True)

                    ns["load_i32"] = load32
                    kept = 2 if byte >= 128 else 1
                    assert scan(raw, length, 1) == (0 if byte == 13 else kept)
                    # Line ends that stay as they are need no search for CR.
                    assert scan(raw, length, 0) == kept
            if length == 0:
                assert scan(raw, 0, 1) == scan(raw, 0, 0) == 1
            rt.free(raw)


def test_file_affine_string_allocation_failure_leaves_consumed_cursor():
    data = b"abc\n" * 100
    rt, ns, file, state, raw, calls, rc = _affine_read_model(data)
    assert rc == len(data) and not calls
    actual = ns["py_str_new"]

    def fail_after_copy(buffer, count):
        # The allocation boundary must receive a separate result buffer,
        # not a borrowed pointer into the decoder that a callback can clear.
        assert buffer.memory is not raw.memory
        assert rt.raw_count(buffer, count) == data
        return None

    ns["py_str_new"] = fail_after_copy
    assert ns["_file_read_body"](file, -1, 0) is None
    assert rt.read(state, ns["_FILE_POSITION"]) == len(data)
    assert rt.read(state, ns["_FILE_LOGICAL_OFFSET"]) == 19 + len(data)
    assert not raw.memory.freed
    ns["py_str_new"] = actual
    assert ns["_file_read_body"](file, -1, 0) == b""


def test_native_file_affine_mixed_read_boundaries(tmp_path):
    path = tmp_path / "affine-mixed.txt"
    # Chunks include ASCII, UTF-8 across 8 KiB boundaries, CR/LF fallback,
    # and an incomplete error-handler unit at EOF.
    path.write_bytes(b"a" * 8191 + "€\n".encode() + b"b" * 8191 + b"\r\n"
                     + b"c" * 8191 + b"\xe2\x82")
    source = textwrap.dedent(f"""
        PATH = {str(path)!r}

        def main() -> None:
            for errors in ("ignore", "replace", "backslashreplace"):
                with open(PATH, "r", encoding="utf-8", errors=errors) as f:
                    expected = f.read()
                    assert f.read() == ""
                    f.seek(0)
                    prefix = f.read(8191)
                    cookie = f.tell()
                    assert f.read(1) == "€"
                    f.seek(cookie)
                    assert prefix + f.read() == expected
                    f.seek(0)
                    first = f.readline()
                    assert first + f.read() == expected
                    f.seek(0)
                    assert f.read(0) == ""
                    assert f.read() == expected
                    print(errors, len(expected), ascii(expected[-8:]))

        main()
        """)
    _run_native_vs_python3(tmp_path, source, "affine_mixed")


def test_file_bulk_unbounded_consumes_complete_utf8_at_old_capacity_boundaries():
    # Each UTF-8 width intersects at least one old growth boundary. Mapped
    # CRLF state and affine raw offsets must have the same partial progress.
    for text in ("a" * 127 + "€" + "b" * 124 + "😀" + "c" * 255 + "é" + "d" * 20,
                 "a" * 126 + "😀" + "b" * 123 + "€" + "c" * 254 + "😀" + "d" * 20):
        for mapped in (False, True):
            source = ("\r\n" + text if mapped else text).encode()
            normalized = source.decode().replace("\r\n", "\n")
            decoded = normalized.encode()
            # Reference growth and cursor at each allocation boundary.
            capacity = used = 0
            checkpoints = []
            for char in normalized:
                width = len(char.encode())
                if used + width > capacity:
                    capacity = max(128 if capacity == 0 else capacity * 2, used + width)
                    checkpoints.append((capacity, used))
                used += width
            for fail_at in range(len(checkpoints) + 1):
                rt, ns, file, state, raw, calls, rc = _affine_read_model(source)
                assert rc == len(decoded)
                old_realloc = ns["realloc"]
                old_copy = ns["memcpy"]
                requests = []
                copies = []

                def realloc(buffer, count):
                    requests.append(count)
                    if fail_at and len(requests) == fail_at:
                        return None
                    return old_realloc(buffer, count)

                def copy(dst, src, count):
                    copies.append(count)
                    return old_copy(dst, src, count)

                ns["realloc"] = realloc
                ns["memcpy"] = copy
                output = ns["_file_read_body"](file, -1, 0)
                expected = checkpoints[:fail_at] if fail_at else checkpoints
                assert requests == [size for size, _ in expected]
                position = checkpoints[fail_at - 1][1] if fail_at else len(decoded)
                assert ns["load_i64"](state, ns["_FILE_POSITION"]) == position
                raw_position = position + (1 if mapped and position else 0)
                assert rt.read(state, ns["_FILE_LOGICAL_OFFSET"]) == 19 + raw_position
                assert sum(copies) == position
                # One maximal copy per capacity interval, not per code point.
                assert len(copies) == (fail_at - 1 if fail_at else len(checkpoints))
                assert output == (None if fail_at else decoded)
                ns["realloc"] = old_realloc
                ns["memcpy"] = old_copy
                assert ns["_file_read_body"](file, -1, 0) == decoded[position:]
                assert rt.read(state, ns["_FILE_LOGICAL_OFFSET"]) == 19 + len(source)


def test_name_that_also_binds_another_object_is_not_a_native_file():
    # The second ``with`` leaves a Mine in the name that held a file. Lowering
    # its calls to py_file_* passed that object to the file runtime.
    program = textwrap.dedent(
        """
        class Mine:
            def seek(self, at, whence=0):
                return 9
            def __enter__(self):
                return self
            def __exit__(self, *details):
                return False

        def rebound(path: str):
            with open(path, "r") as stream:
                stream.seek(0)
            with Mine() as stream:
                return stream.seek(3)

        def reopened(path: str):
            with open(path, "r") as stream:
                stream.seek(0)
            with open(path, "r") as stream:
                return stream.seek(3)
        """
    )
    ir = _compile_to_ll(program, "native_file_rebound_name_ir", mode="on")
    rebound, reopened = _function_body(ir, "rebound"), _function_body(ir, "reopened")
    assert rebound is not None and "@py_file_seek" not in rebound, rebound
    assert reopened is not None and reopened.count("@py_file_seek") == 2, reopened

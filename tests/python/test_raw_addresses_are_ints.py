"""Raw C addresses are ``int`` values in application modules.

Pointer intrinsics (``malloc``, ``ptr_add``, ``stack_alloc``, ...) and
``c_rawptr`` extern results type as ``int`` outside pointer-lane modules, so a
raw address can never be handed to the object refcount protocol as if it were
a ``PyObject*``.  ``c_ptr``/``c_str`` extern returns are rejected in those
modules because the frontend cannot tell an object from raw memory; callers
declare ``c_obj`` or ``c_rawptr``.  Freestanding kernels and runtime ports
(``__pcc_runtime_port__ = True``) keep the pointer lane unchanged.

The host tests pin the static typing; the pcc-compiled probe executes the
lowering (int locals, untyped parameters carrying tagged addresses, tuples of
addresses, extern round trips) on the self backend without libpython.
"""

from __future__ import annotations

import subprocess
import os
import re
import textwrap
from pathlib import Path

import pytest

from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.py_ast import Assign, DynType, FuncDef, FuncType, IntType, Return
from pcc.frontends.python.pipeline import compile_python
from pcc.frontends.python.pipeline_freestanding import (
    source_declares_freestanding_module,
    source_declares_runtime_port_module,
)
from pcc.frontends.python.type_infer import PyFrontendError, infer_module


def _infer(source: str, name: str = "raw_addr_mod"):
    module = parse_and_lift(textwrap.dedent(source).lstrip(), name + ".py", name)
    return infer_module(module)


def _return_type(typed, function_name: str):
    function = next(
        stmt for stmt in typed.body if isinstance(stmt, FuncDef) and stmt.name == function_name
    )
    returned = next(stmt for stmt in function.body if isinstance(stmt, Return))
    assert returned.value is not None
    return returned.value.ty


_INTRINSIC_SOURCE = """
    from pcc.unsafe import malloc, ptr_add, stack_alloc, load_i64, int_to_ptr, null
    from pcc.unsafe import directory_open, directory_next

    def open_stream(path):
        return directory_open(path)

    def read_entry(stream):
        return directory_next(stream)

    def fresh(size: int):
        return malloc(size)

    def shifted(size: int):
        return ptr_add(malloc(size), 8)

    def on_stack():
        return stack_alloc(32)

    def zero():
        return null()

    def word(address: int):
        return load_i64(int_to_ptr(address), 0)
    """


def test_pointer_intrinsics_type_as_int_in_application_modules() -> None:
    typed = _infer(_INTRINSIC_SOURCE)
    for name in ("fresh", "shifted", "on_stack", "zero", "open_stream", "read_entry"):
        assert isinstance(_return_type(typed, name), IntType), name
    assert isinstance(_return_type(typed, "word"), IntType)


@pytest.mark.parametrize("directive", ["__pcc_freestanding__", "__pcc_runtime_port__"])
def test_pointer_lane_modules_keep_pointer_intrinsics_dynamic(directive: str) -> None:
    typed = _infer(directive + " = True\n" + textwrap.dedent(_INTRINSIC_SOURCE))
    for name in ("fresh", "shifted", "on_stack", "zero", "open_stream", "read_entry"):
        assert isinstance(_return_type(typed, name), DynType), name


def test_extern_c_rawptr_returns_int_and_c_obj_returns_object() -> None:
    typed = _infer(
        """
        from pcc.extern import c_int64, c_obj, c_ptr, c_rawptr, extern

        _utf8 = extern("py_str_utf8", (c_ptr,), c_rawptr)
        _bytes_new = extern("py_bytes_new", (c_ptr, c_int64), c_obj)

        def address(text: str):
            return _utf8(text)

        def payload(text: str):
            return _bytes_new(_utf8(text), 3)
        """
    )
    declarations = [stmt for stmt in typed.body if isinstance(stmt, Assign)]
    assert isinstance(declarations[0].targets[0].ty, FuncType)
    assert isinstance(declarations[0].targets[0].ty.ret, IntType)
    assert isinstance(declarations[1].targets[0].ty.ret, DynType)
    assert isinstance(_return_type(typed, "address"), IntType)
    assert isinstance(_return_type(typed, "payload"), DynType)


@pytest.mark.parametrize("marker", ["c_ptr", "c_str"])
def test_ambiguous_pointer_extern_returns_are_rejected(marker: str) -> None:
    with pytest.raises(PyFrontendError) as raised:
        _infer(
            f"""
            from pcc.extern import c_ptr, c_str, extern

            _lookup = extern("getenv", (c_ptr,), {marker})

            def home():
                return _lookup("HOME")
            """
        )
    message = str(raised.value)
    assert "ambiguous between a Python object and a raw address" in message
    assert "c_obj" in message and "c_rawptr" in message


@pytest.mark.parametrize("directive", ["__pcc_freestanding__", "__pcc_runtime_port__"])
def test_pointer_lane_modules_still_accept_c_ptr_returns(directive: str) -> None:
    typed = _infer(
        directive
        + " = True\n"
        + textwrap.dedent(
            """
            from pcc.extern import c_ptr, extern

            _lookup = extern("getenv", (c_ptr,), c_ptr)

            def home():
                return _lookup("HOME")
            """
        )
    )
    assert isinstance(_return_type(typed, "home"), DynType)


def test_runtime_port_directive_scanner_matches_the_freestanding_contract() -> None:
    assert source_declares_runtime_port_module("__pcc_runtime_port__ = True\n")
    assert not source_declares_runtime_port_module("__pcc_freestanding__ = True\n")
    assert not source_declares_freestanding_module("__pcc_runtime_port__ = True\n")
    assert not source_declares_runtime_port_module("def f():\n    __pcc_runtime_port__ = True\n")
    # A docstring line that starts with ``class `` must not hide the directive.
    grammar_docstring = '"""Grammar::\n\n    class := SP* candidate\n"""\n__pcc_runtime_port__ = True\n'
    assert source_declares_runtime_port_module(grammar_docstring)
    assert not source_declares_freestanding_module(grammar_docstring)


def test_every_non_freestanding_runtime_port_declares_the_directive() -> None:
    """The object-model kernel builds objects out of raw memory; every port
    module must opt into the pointer lane explicitly."""
    ports = Path(__file__).resolve().parents[2] / "pcc" / "runtime" / "py"
    missing = []
    for path in sorted(ports.glob("*.py")):
        source = path.read_text(encoding="utf-8")
        if source_declares_freestanding_module(source):
            continue
        if not source_declares_runtime_port_module(source):
            missing.append(path.name)
    assert missing == []


_PROBE = """
    from pcc.extern import c_int64, c_obj, c_ptr, c_rawptr, extern
    from pcc.unsafe import free, load_i64, load_i8, malloc, ptr_add, ptr_is_null, store_i64, strlen

    _bytes_new = extern("py_bytes_new", (c_ptr, c_int64), c_obj)
    _str_utf8 = extern("py_str_utf8", (c_ptr,), c_rawptr)


    def fill(base, count: int) -> int:
        i = 0
        total = 0
        while i < count:
            store_i64(base, i * 8, i * 3)
            total += i * 3
            i += 1
        return total


    def sum_words(base: int, count: int) -> int:
        i = 0
        total = 0
        while i < count:
            total += load_i64(base, i * 8)
            i += 1
        return total


    def pair_of_buffers(size: int):
        return (malloc(size), malloc(size))


    def lengths(base):
        return (strlen(base), strlen(base + 1))


    def main() -> int:
        buf = malloc(64)
        if ptr_is_null(buf) != 0:
            return 1
        print(fill(buf, 8), sum_words(buf, 8))
        print(load_i64(ptr_add(buf, 8), 0))
        pair = pair_of_buffers(16)
        a = pair[0]
        b = pair[1]
        store_i64(a, 0, 11)
        store_i64(b, 0, 22)
        print(load_i64(a, 0) + load_i64(b, 0))
        print(a == b, a != b)
        text = _str_utf8("hey")
        print(load_i8(text, 0), load_i8(text, 2))
        print(strlen(text), lengths(text))
        payload = _bytes_new(text, 3)
        print(payload == b"hey", len(payload))
        print(isinstance(buf, int))
        free(buf)
        free(a)
        free(b)
        return 0


    print("rc", main())
    """

_PROBE_EXPECTED = "84 84\n3\n33\nFalse True\n104 121\n3 (3, 2)\nTrue 3\nTrue\nrc 0\n"


def test_raw_word_literals_use_immediates_and_keep_checked_offsets(tmp_path):
    source = tmp_path / "raw_word.py"
    output = tmp_path / "raw_word.ll"
    source.write_text("""from pcc.unsafe import load_i64, store_i64, ptr_add
def fixed(base: int):
    store_i64(base, 16, 42)
    return load_i64(base, 16)

def variable(base: int, offset: int):
    return load_i64(base, offset)

def wide(base: int):
    return ptr_add(base, 18446744073709551616)
""")
    compile_python(str(source), str(output), emit_llvm_only=True, python_library=True,
                   backend="self", ir_scaffold_mode="on")
    text = output.read_text()

    def body(name):
        return text.split("@user_raw_word_" + name + "(", 1)[1].split("\n}", 1)[0]

    fixed = body("fixed")
    assert len([line for line in fixed.splitlines()
                if "getelementptr i8" in line and line.endswith(", i64 16")]) == 2
    assert "store i64 42," in fixed
    for name in ("variable", "wide"):
        checked = body(name)
        assert "unsafe.integer.argument" in checked
        # Both the integer address and the offset require a conversion.
        assert checked.count("@py_int_to_i64_lane(") >= 2
        assert "unsafe.integer.cleanup" in checked


def test_raw_addresses_execute_as_ints_on_the_self_backend(tmp_path: Path) -> None:
    src = tmp_path / "raw_addresses_probe.py"
    exe = tmp_path / "raw_addresses_probe"
    src.write_text(textwrap.dedent(_PROBE).lstrip(), encoding="utf-8")
    compile_python(
        str(src),
        str(exe),
        ir_scaffold_mode="on",
        backend="self",
    )
    done = subprocess.run([str(exe)], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    assert done.stdout == _PROBE_EXPECTED


_LINUX, _DARWIN, _WINDOWS = "x86_64-unknown-linux-gnu", "arm64-apple-macosx11.0", "x86_64-pc-windows-msvc"

# Operations that hand addresses to the system, by the targets that have them.
# ``a`` and ``b`` have no static type; each is an address wherever it stands.
_SYSTEM_OPERATIONS = (
    ((_LINUX, _DARWIN, _WINDOWS), (
        "access(a, 0)", "change_directory(a)", "chmod_file(a, 0)", "clock_gettime(0, a)", "cpu_query(a, 8)",
        "fstat_fields(0, a)", "getcwd(a, 8)", "getenv(a)", "is_symlink(a)", "lstat_fields(a, b)",
        "lstat_kind(a)", "mkdir(a, 0)", "mkdir_at(a, 0, 0)", "nanosleep(a, b)", "open_file(a, 0, 0)",
        "open_file_flags(a, 0, 0, 0)", "open_pipe(a)", "open_readonly(a)", "poll_many(a, 1, 0)",
        "readlink(a, b, 8)", "rename_file(a, b)", "setenv(a, b, 1)", "socket_bind(0, a, 8)",
        "socket_connect(0, a, 8)", "socket_getsockopt(0, 0, 0, a, 4)", "socket_peername(0, a, 8)",
        "socket_recv(0, a, 8, 0)", "socket_recvfrom(0, a, 8, 0, b, a)", "socket_send(0, a, 8, 0)",
        "socket_sendto(0, a, 8, 0, b, 8)", "socket_setsockopt(0, 0, 0, a, 4)", "socket_sockname(0, a, 8)",
        "spawn_process(a, b, a, 0)", "spawn_process_pipe(a, b, a, 0, b)",
        "spawn_process_redirect(a, b, a, b, 0, 1, 2, 0, 3)", "stat_fields(a, b)", "stat_kind(a)",
        "stat_mtime(a)", "stat_size(a)", "strlen(a)", "symlink_file(a, b, 0)", "terminal_window_size(0, a)",
        "uname(a)", "uname_field(a, 0)", "unlinkat(a, 0)", "unsetenv(a)", "utime_file(a, b)",
        "utimens_file(a, b, 0)", "waitpid(0, a, 0)", "write_no_sigpipe(0, a, 8)",
    )),
    ((_LINUX,), ("epoll_wait(0, a, 1, 0)",)),
    ((_LINUX, _DARWIN), ("publish_environ(a)",)),
    ((_WINDOWS,), ("windows_full_path(a, b, 8)", "windows_real_path(a, b, 8)", "windows_socket_poll_many(a, 1, 0)")),
    ((_DARWIN,), ("darwin_libsystem_symbol(a)", "kevent_call(0, a, 0, b, 0, a)", "sha256_compress_block(a, b, a)")),
)


@pytest.mark.parametrize("target", (_LINUX, _DARWIN, _WINDOWS))
def test_system_operations_decode_a_dynamic_address(tmp_path, target):
    operations = [item for targets, items in _SYSTEM_OPERATIONS if target in targets for item in items]
    names = sorted({item.partition("(")[0] for item in operations})
    source = tmp_path / "operations.py"
    output = tmp_path / "operations.ll"
    source.write_text("from pcc.unsafe import " + ", ".join(names) + "\n" + "".join(
        f"def operation_{index}(a, b):\n    return {item}\n" for index, item in enumerate(operations)
    ), encoding="utf-8")
    compile_python(str(source), str(output), emit_llvm_only=True, python_library=True,
                   backend="self", ir_scaffold_mode="on", target_triple=target)
    text = output.read_text(encoding="utf-8")
    decoded = {}
    for index, item in enumerate(operations):
        body = text.split(f"@user_operations_operation_{index}(", 1)[1].split("\n}", 1)[0]
        decoded[item] = len(re.findall(r"%unsafe\.dyn\.is_tagged\S* = icmp", body))
    assert decoded == {item: len(re.findall(r"\b[ab]\b", item)) for item in operations}


@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_system_operations_reach_dynamic_addresses(tmp_path, pcc_runtime_archive):
    source = tmp_path / "files.py"
    binary = tmp_path / "files"
    source.write_text(textwrap.dedent("""
        from pcc.unsafe import (
            access, close, cstr, getenv, load_i8, mkdir, open_file, ptr_is_null, readlink, rename_file, setenv,
            stack_alloc, stat_kind, strlen, symlink_file, unlinkat, unsetenv, write,
        )

        def change(folder, moved, link, buffer):
            print(mkdir(folder, 448), access(folder, 0), rename_file(folder, moved), access(folder, 0) < 0)
            print(symlink_file(moved, link, 1), readlink(link, buffer, 16), load_i8(buffer, 0), stat_kind(link))
            print(unlinkat(link, 0), unlinkat(moved, 1), stat_kind(moved))

        def store(path, text):
            fd = open_file(path, 1, 1)
            print(write(fd, text, strlen(text)), close(fd), unlinkat(path, 0))

        def environment(name, value):
            print(setenv(name, value, 1), strlen(getenv(name)), unsetenv(name), ptr_is_null(getenv(name)) != 0)

        def main():
            change(cstr("folder"), cstr("moved"), cstr("link"), stack_alloc(16))
            store(cstr("text"), cstr("words"))
            environment(cstr("PCC_DYNAMIC_ADDRESS"), cstr("value"))

        main()
        """).lstrip(), encoding="utf-8")
    compile_python(str(source), str(binary), ir_scaffold_mode="on", backend="self",
                   runtime_archive=str(pcc_runtime_archive))
    done = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=20)
    assert done.returncode == 0, done.stderr
    assert done.stdout == "0 0 0 True\n0 5 109 2\n0 0 0\n5 0 0\n0 5 0 True\n"


@pytest.mark.parametrize("directive", ["", "__pcc_runtime_port__ = True\n"])
def test_pointer_difference_decodes_dynamic_address_arguments(tmp_path, pcc_runtime_archive, directive):
    src = tmp_path / "address_difference.py"
    exe = tmp_path / "address_difference"
    # A runtime port names each raw pointer that crosses a function boundary.
    typed, result = (": c_ptr", " -> c_ptr") if directive else ("", "")
    src.write_text(directive + '''from pcc.extern import c_ptr
from pcc.unsafe import malloc, free, ptr_add, ptr_diff, null
def difference(leftTYPED, rightTYPED):
    return ptr_diff(left, right)
def aligned_4k(pointerTYPED)RESULT:
    address = ptr_diff(pointer, null())
    return ptr_add(pointer, ((address + 4095) // 4096) * 4096 - address)
def main():
    base = malloc(8192)
    interior = ptr_add(base, 3)
    assert difference(interior, base) == 3
    assert difference(base, interior) == -3
    aligned = aligned_4k(base)
    assert difference(aligned, null()) % 4096 == 0
    assert 0 <= difference(aligned, base) < 4096
    free(base)
    print("ADDRESS_DIFFERENCE_OK")
main()
'''.replace("TYPED", typed).replace("RESULT", result))
    compile_python(str(src), str(exe), ir_scaffold_mode="on",
                   backend="self", runtime_archive=str(pcc_runtime_archive))
    for backend in (0,):
        done = subprocess.run([str(exe)], env=dict(os.environ, PCC_GC_BACKEND=str(backend)),
                              capture_output=True, text=True, timeout=20)
        assert done.returncode == 0, f"GC{backend}: {done.stdout}{done.stderr}"
        assert done.stdout.strip() == "ADDRESS_DIFFERENCE_OK"


def test_directory_entry_keeps_its_byte_address(tmp_path, pcc_runtime_archive):
    # Darwin places d_name 21 bytes into the record. Treating its low bit
    # as a boxed integer tag would shift the address before the first load.
    src = tmp_path / "directory.py"
    exe = tmp_path / "directory_probe"
    directory = tmp_path / "entries"
    directory.mkdir()
    (directory / "x").write_bytes(b"")
    src.write_text("""from pcc.unsafe import (
    cstr, directory_close, directory_entry_type, directory_error,
    directory_next, directory_open, load_i8, ptr_is_null,
)

def classify(stream, entry):
    return directory_entry_type(stream, entry)

def main():
    stream = directory_open(cstr("."))
    assert not ptr_is_null(stream)
    found = 0
    try:
        while True:
            entry = directory_next(stream)
            if ptr_is_null(entry):
                assert directory_error(stream) == 0
                break
            if load_i8(entry, 0) == 120 and load_i8(entry, 1) == 0:
                assert classify(stream, entry) in (0, 1)
                found += 1
    finally:
        assert directory_close(stream) == 0
    print(found)

main()
""")
    compile_python(str(src), str(exe), ir_scaffold_mode="on",
                   backend="self", runtime_archive=str(pcc_runtime_archive))
    done = subprocess.run([str(exe)], cwd=directory, capture_output=True, text=True, timeout=20)
    assert done.returncode == 0, done.stderr
    assert done.stdout == "1\n"


def test_runtime_port_sibling_keeps_the_pointer_lane_when_compiled_in_a_closure(tmp_path: Path) -> None:
    """A runtime-port module imported by an application is compiled as a
    closure sibling; it must keep pointer-lane lowering (no run-time untag
    select, no precise-stack-map ambiguity) exactly as when compiled alone."""
    port = tmp_path / "port_words.py"
    port.write_text(
        textwrap.dedent(
            """
            \"\"\"A tiny runtime-port style module: raw memory becomes a payload.\"\"\"
            __pcc_runtime_port__ = True

            from pcc.extern import c_abi_export
            from pcc.unsafe import load_i64, malloc, store_i64


            def _fill(base, count: int) -> int:
                i = 0
                while i < count:
                    store_i64(base, i * 8, i + 1)
                    i += 1
                return count


            @c_abi_export("port_words_sum")
            def port_words_sum(count: int) -> int:
                base = malloc(count * 8)
                _fill(base, count)
                total = 0
                i = 0
                while i < count:
                    total += load_i64(base, i * 8)
                    i += 1
                return total
            """
        ).lstrip(),
        encoding="utf-8",
    )
    app = tmp_path / "app.py"
    app.write_text(
        textwrap.dedent(
            """
            from pcc.extern import c_int64, extern

            import port_words  # noqa: F401  (compiled into this closure)

            _sum = extern("port_words_sum", (c_int64,), c_int64)
            print(_sum(4))
            """
        ).lstrip(),
        encoding="utf-8",
    )
    exe = tmp_path / "app"
    compile_python(str(app), str(exe), ir_scaffold_mode="on", backend="self")
    done = subprocess.run([str(exe)], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    assert done.stdout == "10\n"

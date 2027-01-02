"""Public C-frontend coverage for the shared pcc-Python libc link mode."""

from __future__ import annotations

import ast
import hashlib
import json
import platform
import re
import signal
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.driver.cli_core import cli_main
from pcc.driver.project import collect_translation_units
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator, FREESTANDING_C_LIBC_PY_MODULES


@pytest.mark.parametrize(
    "link_args",
    [
        ["-pie"],
        ["-static-pie"],
        ["-Wl,-pie"],
        ["-Wl,--pic-executable"],
        ["-Wl,-static,-pie"],
        ["-Xlinker", "-pie"],
        ["-Xlinker=--pic-executable"],
        ["-shared"],
        ["-Wl,--shared"],
        ["-Wl,-Bshareable"],
        ["-Xlinker", "--relocatable"],
    ],
)
def test_linux_freestanding_libc_rejects_pie_link_args_before_link_setup(
    monkeypatch, link_args
):
    evaluator = CEvaluator(target_triple="x86_64-unknown-linux-gnu")

    def unexpected_link_setup(*_args, **_kwargs):
        raise AssertionError("PIE link args must fail before freestanding setup")

    monkeypatch.setattr(evaluator, "_freestanding_link_inputs", unexpected_link_setup)

    with pytest.raises(RuntimeError, match="fixed ET_EXEC.*PIE/static-PIE"):
        evaluator.run_compiled_translation_units_with_system_cc(
            [],
            optimize=False,
            link_args=link_args,
            freestanding_libc=True,
        )


def test_c_cli_linux_freestanding_libc_rejects_pie_before_compilation(
    tmp_path, monkeypatch, capsys
):
    source = tmp_path / "main.c"
    source.write_text("int main(void) { return 0; }\n", encoding="utf-8")
    monkeypatch.delenv("PCC_RUNTIME_CC", raising=False)
    monkeypatch.delenv("PCC_RUNTIME_HIGH", raising=False)

    def unexpected_compile(*_args, **_kwargs):
        raise AssertionError("PIE link args must fail before C compilation")

    monkeypatch.setattr(CEvaluator, "compile_translation_units", unexpected_compile)

    result = cli_main(
        [
            "--target=x86_64-unknown-linux-gnu",
            "--freestanding-libc",
            "--link-arg=-pie",
            str(source),
        ]
    )

    assert result == 1
    error = capsys.readouterr().err
    assert "fixed ET_EXEC" in error
    assert "PIE/static-PIE" in error
    assert "-pie" in error


def test_linux_freestanding_libc_forwards_non_pie_link_args(
    monkeypatch,
):
    evaluator = CEvaluator(target_triple="x86_64-unknown-linux-gnu")
    link_calls = []

    monkeypatch.setattr(
        evaluator,
        "_freestanding_link_inputs",
        lambda _tmpdir, *, enabled, timeout: (
            ["start.s"],
            ["-nostdlib", "-static", "-no-pie"],
            ["runtime.a"],
        ),
    )

    def fake_run(command, **_kwargs):
        link_calls.append(command)
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr("pcc.frontends.c.evaluator.c_evaluator.subprocess.run", fake_run)
    allowed = ["-Wl,-Map,freestanding.map", "-no-pie", "./libpie-helper.a"]

    result = evaluator.run_compiled_translation_units_with_system_cc(
        [],
        optimize=False,
        link_args=allowed,
        freestanding_libc=True,
    )

    assert result.returncode == 0
    assert link_calls[0][-4:-1] == allowed


def test_c_cli_freestanding_libc_runs_pcc_python_mem_and_allocator(tmp_path):
    source = tmp_path / "freestanding_consumer.c"
    source.write_text(
        "typedef unsigned long size_t;\n"
        "void *malloc(size_t);\n"
        "void free(void *);\n"
        "void *memcpy(void *, const void *, size_t);\n"
        "size_t strlen(const char *);\n"
        "int main(void) {\n"
        "    const char *source = \"pcc-python\";\n"
        "    char *copy = (char *)malloc(16);\n"
        "    if (copy == (void *)0) return 10;\n"
        "    memcpy(copy, source, 11);\n"
        "    int ok = strlen(copy) == 10 && copy[4] == 'p';\n"
        "    free(copy);\n"
        "    return ok ? 0 : 11;\n"
        "}\n",
        encoding="utf-8",
    )

    result = cli_main(["--backend=self", "--freestanding-libc", str(source)])

    assert result == 0


def test_c_cli_freestanding_libc_link_map_selects_only_pcc_python_libc(
    tmp_path,
):
    source = tmp_path / "link_map_consumer.c"
    link_map = tmp_path / "freestanding.map"
    source.write_text(
        "typedef unsigned long size_t;\n"
        "void *malloc(size_t);\n"
        "void free(void *);\n"
        "size_t strlen(const char *);\n"
        "int main(void) {\n"
        "    char *value = (char *)malloc(8);\n"
        "    if (value == (void *)0) return 20;\n"
        "    value[0] = 'o'; value[1] = 'k'; value[2] = 0;\n"
        "    int ok = strlen(value) == 2;\n"
        "    free(value);\n"
        "    return ok ? 0 : 21;\n"
        "}\n",
        encoding="utf-8",
    )

    if sys.platform == "darwin":
        link_map_arg = "--link-arg=-Wl,-map," + str(link_map)
    else:
        assert sys.platform.startswith("linux")
        link_map_arg = "--link-arg=-Wl,-Map," + str(link_map)

    result = cli_main(
        ["--backend=self", "--freestanding-libc", link_map_arg, str(source)]
    )

    assert result == 0
    ownership = link_map.read_text(encoding="utf-8")
    assert "vendor_" not in ownership
    if sys.platform == "darwin":
        assert "libpy_runtime_pcc_py.a(freestanding_allocator.o)" in ownership
        assert "libpy_runtime_pcc_py.a(freestanding_mem_str.o)" in ownership
        declared = [
            json.loads(line[len("# declared_library "):])
            for line in ownership.splitlines()
            if line.startswith("# declared_library ")
        ]
        assert declared == [
            {"ordinal": 1, "install_name": "/usr/lib/libSystem.B.dylib"}
        ]
        imports = [
            json.loads(line[len("# dynamic_import "):])
            for line in ownership.splitlines()
            if line.startswith("# dynamic_import ")
        ]
        # The owned image declares libSystem as the import provider. It does
        # not consume SDK .tbd files or establish physical reexport owners.
        # In addition to pages, the allocator owns TLS magazines and its
        # double-free audit. Require exactly its tested platform boundary.
        from tests.python.test_freestanding_allocator import PLATFORM_IMPORTS

        assert {item["symbol"] for item in imports} == PLATFORM_IMPORTS
        assert all(item["library_ordinal"] == 1 and item["weak"] is False
                   for item in imports)
        assert ".tbd" not in ownership
    else:
        assert "libpy_runtime_pcc_py.a(freestanding_allocator.o)" in ownership
        assert "libpy_runtime_pcc_py.a(freestanding_mem_str.o)" in ownership
        assert "libc.a" not in ownership
    # Attribute the bytes actually selected by the owned linker to the
    # admitted production archive, without manufacturing a C-only alias.
    for member in ("freestanding_allocator.o", "freestanding_mem_str.o"):
        selected = re.search(
            r"^(.+libpy_runtime_pcc_py\.a)\(" + re.escape(member)
            + r"\) archive_sha256=([0-9a-f]{64}) member_sha256=([0-9a-f]{64})$",
            ownership,
            re.MULTILINE,
        )
        assert selected is not None, member
        archive_bytes = Path(selected.group(1)).read_bytes()
        assert hashlib.sha256(archive_bytes).hexdigest() == selected.group(2)
        if sys.platform == "darwin":
            from pcc.backend.macho_archive import read_archive

            member_bytes = {item.name: item.data for item in read_archive(archive_bytes)}[member]
        else:
            from pcc.backend.elf_x86_64 import read_archive_payloads

            member_bytes = dict(read_archive_payloads(archive_bytes))[member]
        assert hashlib.sha256(member_bytes).hexdigest() == selected.group(3)


def test_c_freestanding_libc_link_view_lists_only_pcc_python_sources():
    runtime_py = Path(__file__).resolve().parents[2] / "pcc" / "runtime" / "py"
    assert FREESTANDING_C_LIBC_PY_MODULES == (
        "freestanding_mem_str",
        "freestanding_sort",
        "freestanding_libc_portable",
        "freestanding_strtoint",
        "freestanding_libc_numeric",
        "freestanding_allocator",
        "freestanding_platform_io",
        "freestanding_platform_fs",
        "freestanding_platform_env",
        "freestanding_platform_system",
        "freestanding_platform_time",
        "freestanding_platform_process",
        "freestanding_platform_socket",
        "freestanding_stdio",
        "freestanding_scan",
        "freestanding_linux_libc",
        "freestanding_linux_files",
        "freestanding_linux_links",
        "freestanding_linux_names",
        "freestanding_linux_interfaces",
        "freestanding_posix_fnmatch",
        "freestanding_posix_files",
        "freestanding_internet_text",
        "freestanding_c_library",
        "freestanding_c_math",
        "freestanding_linux_c_system",
        "freestanding_linux_posix",
        "freestanding_linux_directory",
        "freestanding_c_locale",
        "freestanding_linux_time",
        "freestanding_time_calendar",
        "freestanding_time_format",
        "freestanding_time_parse",
        "freestanding_posix_timezone",
        "freestanding_libc_common",
        "freestanding_errno",
        "freestanding_gc_state",
        "freestanding_runtime_traps",
        "freestanding_process_main",
        "freestanding_process_threads",
        "freestanding_linux_static_loader",
    )
    for module_name in FREESTANDING_C_LIBC_PY_MODULES:
        source = runtime_py / (module_name + ".py")
        assert source.is_file(), module_name
        assert "__pcc_freestanding__ = True" in source.read_text(encoding="utf-8")
        assert not source.with_suffix(".c").exists(), module_name
        assert not source.with_suffix(".s").exists(), module_name


def test_linux_freestanding_c_archive_closes_explicit_symbol_dependencies():
    runtime_py = Path(__file__).resolve().parents[2] / "pcc" / "runtime" / "py"
    exports = {}
    externs = set()
    globals_ = {}
    global_refs = set()
    modules = FREESTANDING_C_LIBC_PY_MODULES + ("freestanding_c_linux_start",)
    for module_name in modules:
        tree = ast.parse((runtime_py / (module_name + ".py")).read_text("utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                continue
            if node.func.id in {"c_abi_export", "c_abi_typed_export"}:
                symbol = ast.literal_eval(node.args[0])
                assert symbol not in exports, (symbol, exports.get(symbol), module_name)
                exports[symbol] = module_name
            elif node.func.id == "extern":
                externs.add(ast.literal_eval(node.args[0]))
            elif node.func.id.startswith(("define_global_", "define_thread_local_")):
                symbol = ast.literal_eval(node.args[0])
                assert symbol not in globals_, (symbol, globals_.get(symbol), module_name)
                globals_[symbol] = module_name
            elif node.func.id in {"global_addr", "global_load_ptr", "global_store_ptr"}:
                global_refs.add(ast.literal_eval(node.args[0]))
    # The C translation unit supplies main; the private archive must supply
    # every explicit runtime extern, including startup exit and libc errno.
    assert externs - exports.keys() == {"main"}
    assert exports["lseek"] == "freestanding_linux_libc"
    assert exports["stat"] == "freestanding_linux_files"
    assert exports["localtime"] == "freestanding_linux_time"
    assert exports["pcc_errno_set"] == "freestanding_errno"
    for symbol in ("strtol", "strtoul", "strtoll", "strtoull"):
        assert exports[symbol] == "freestanding_strtoint"
    for symbol in ("sscanf", "vsscanf"):
        assert exports[symbol] == "freestanding_scan"
    assert exports["pcc_numeric_scan_double"] == "freestanding_libc_numeric"
    assert exports["bsearch"] == exports["qsort"] == "freestanding_sort"
    for symbol in ("trunc", "copysign", "strtof"):
        assert exports[symbol] == "freestanding_libc_numeric"
    assert exports["pcc_process_call_main"] == exports["pcc_process_main_boundary"] == "freestanding_process_main"
    assert exports.keys().isdisjoint(globals_)
    # GNU ld supplies these bounds, and the driver the table of exported names.
    # All other global references must resolve inside this standalone archive,
    # not through the separate full runtime.
    assert global_refs - globals_.keys() == {
        "__init_array_start", "__init_array_end",
        "__fini_array_start", "__fini_array_end", "__pcc_elf_host_exports",
    }
    assert globals_["pcc_errno_storage"] == "freestanding_errno"
    assert globals_["pcc_process_main_anchor"] == "freestanding_process_main"
    assert globals_["pcc_sole_thread"] == globals_["pcc_one_runs"] == "freestanding_process_threads"
    assert globals_["pcc_gc_refcount_provenance_probe"] == "freestanding_gc_state"


def test_null_callee_trap_has_one_freestanding_runtime_owner():
    from pcc.frontends.python.owned_runtime_build import runtime_modules

    runtime_root = Path(__file__).resolve().parents[2] / "pcc" / "runtime"
    modules = set()
    for target in (
        "x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu",
        "arm64-apple-darwin", "x86_64-pc-windows-msvc",
    ):
        inventory = runtime_modules(str(runtime_root), target)
        assert inventory.count("freestanding_runtime_traps") == 1
        modules.update(inventory)
    owners = []
    for module_name in sorted(modules):
        source = (runtime_root / "py" / (module_name + ".py")).read_text("utf-8")
        if "pcc_null_callee_trap" not in source:
            continue
        for node in ast.walk(ast.parse(source)):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in {"c_abi_export", "c_abi_typed_export"}
                and ast.literal_eval(node.args[0]) == "pcc_null_callee_trap"
            ):
                owners.append(module_name)
    assert owners == ["freestanding_runtime_traps"]


def _assert_linux_standalone_archive_closure(archive_path, required_symbols):
    from pcc.backend.elf_x86_64 import read_archive, select_archive_members

    members = read_archive(Path(archive_path).read_bytes())
    selected = []
    _objects, unresolved = select_archive_members(
        members,
        required_symbols | {"pcc_platform_env_init", "exit", "pcc_process_call_main"},
        already_defined={
            "_GLOBAL_OFFSET_TABLE_", "__init_array_start", "__init_array_end",
            "__fini_array_start", "__fini_array_end",
        },
        selected_names=selected,
    )
    # Inspect actual emitted references: the backend can insert a runtime
    # symbol (for example the null-callee trap) absent from source externs.
    assert not unresolved, sorted(unresolved)
    needs_trap = "pcc_null_callee_trap" in required_symbols
    assert "freestanding_runtime_traps.o" in selected or not needs_trap
    assert "freestanding_process_main.o" in selected


def _check_linux_standalone_link_inputs(monkeypatch, evaluator, required_symbols):
    original = evaluator._freestanding_link_inputs

    def checked(tmpdir, *, enabled, timeout):
        result = original(tmpdir, enabled=enabled, timeout=timeout)
        assert enabled
        assert len(result[2]) == 1
        _assert_linux_standalone_archive_closure(result[2][0], required_symbols)
        return result

    monkeypatch.setattr(evaluator, "_freestanding_link_inputs", checked)


@pytest.mark.pcc_gate(
    unavailable=None
    if sys.platform.startswith("linux")
    and platform.machine().lower() in {"x86_64", "amd64"}
    else "the standalone system-cc freestanding archive requires Linux x86_64"
)
def test_linux_freestanding_system_link_calls_main_through_owned_provider(tmp_path, monkeypatch):
    from pcc.backend.elf_x86_64 import EM_X86_64
    from tests.freestanding_archive_provider import require_elf_archive_function

    source = tmp_path / "main_provider.c"
    source.write_text(
        "int main(int argc, char **argv) { return argc == 2 && argv[1][0] == 65 ? 0 : 76; }\n",
        encoding="utf-8",
    )
    units, base_dir = collect_translation_units(str(source))
    evaluator = CEvaluator(backend="self", target_triple="x86_64-unknown-linux-gnu")
    compiled = evaluator.compile_translation_units(units, base_dir=base_dir)
    original = evaluator._freestanding_link_inputs
    witnesses = []

    def observe(tmpdir, *, enabled, timeout):
        result = original(tmpdir, enabled=enabled, timeout=timeout)
        assert enabled and len(result[2]) == 1
        archive = result[2][0]
        assert Path(archive).name == "libpcc_freestanding_c.a"
        for symbol in ("pcc_process_call_main", "pcc_process_main_boundary"):
            witnesses.append(require_elf_archive_function(
                archive, member_name="freestanding_process_main.o",
                symbol_name=symbol, machine=EM_X86_64,
            ))
        # The trap remains available even when this small C program never
        # references it. Its separate fatal-contract test requires execution.
        require_elf_archive_function(
            archive, member_name="freestanding_runtime_traps.o",
            symbol_name="pcc_null_callee_trap", machine=EM_X86_64,
        )
        return result

    monkeypatch.setattr(evaluator, "_freestanding_link_inputs", observe)
    link_map = tmp_path / "main_provider.map"
    result = evaluator.run_compiled_translation_units_with_system_cc(
        compiled, base_dir=base_dir, prog_args=["A"],
        link_args=["-Wl,-Map," + str(link_map)], freestanding_libc=True,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
    assert len(witnesses) == 2
    assert witnesses[0]["member_sha256"] == witnesses[1]["member_sha256"]
    ownership = link_map.read_text(encoding="utf-8")
    assert re.search(r"libpcc_freestanding_c\.a\(freestanding_process_main\.o\)\s+\S+ \(pcc_process_call_main\)", ownership)
    assert "libpy_runtime_pcc_py.a" not in ownership and "libc.a" not in ownership


@pytest.mark.pcc_gate(
    unavailable=None
    if sys.platform.startswith("linux")
    and platform.machine().lower() in {"x86_64", "amd64"}
    else "the standalone system-cc freestanding archive requires Linux x86_64"
)
def test_linux_freestanding_system_link_runs_lseek_and_errno(tmp_path, monkeypatch):
    source = tmp_path / "seek_consumer.c"
    output = tmp_path / "seek_consumer.bin"
    link_map = tmp_path / "seek_consumer.map"
    source.write_text(
        r"""
int open(const char *, int, ...);
int close(int);
long lseek(int, long, int);
int *__errno_location(void);

int main(int argc, char **argv) {
    if (argc != 2) return 30;
    int *error = __errno_location();
    if (*error != 0) return 31;
    *error = 123;
    int fd = open(argv[1], 66, 0600);
    if (fd < 0 || *error != 123) return 32;
    long large = 4294967296L + 19;
    if (lseek(fd, large, 0) != large) return 33;
    if (lseek(fd, -7, 1) != large - 7) return 34;
    if (lseek(fd, 0, 1) != large - 7 || *error != 123) return 35;
    if (lseek(-1, 0, 0) != -1 || *error != 9) return 36;
    if (__errno_location() != error) return 37;
    if (lseek(fd, 0, 0) != 0 || *error != 9) return 38;
    if (close(fd) != 0 || *error != 9) return 39;
    return 0;
}
""",
        encoding="utf-8",
    )
    units, base_dir = collect_translation_units(str(source))
    evaluator = CEvaluator(backend="self", target_triple="x86_64-unknown-linux-gnu")
    compiled_units = evaluator.compile_translation_units(units, base_dir=base_dir)
    _check_linux_standalone_link_inputs(
        monkeypatch, evaluator, {"__errno_location", "open", "close", "lseek"},
    )
    # Exercise the exact private-archive route used by the zlib oracle, not
    # the separately built main runtime used by the owned-link CLI tests.
    result = evaluator.run_compiled_translation_units_with_system_cc(
        compiled_units,
        base_dir=base_dir,
        prog_args=[str(output)],
        link_args=["-Wl,-Map," + str(link_map)],
        freestanding_libc=True,
    )
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert output.stat().st_size == 0  # Seeking past 4 GiB writes no file data.
    ownership = link_map.read_text(encoding="utf-8")
    for module_name in (
        "freestanding_linux_libc", "freestanding_errno", "freestanding_process_main",
    ):
        assert "libpcc_freestanding_c.a(" + module_name + ".o)" in ownership
    assert "libpy_runtime_pcc_py.a" not in ownership
    assert "libc.a" not in ownership


@pytest.mark.pcc_gate(
    unavailable=None
    if sys.platform.startswith("linux")
    and platform.machine().lower() in {"x86_64", "amd64"}
    else "the standalone system-cc freestanding archive requires Linux x86_64"
)
def test_linux_freestanding_system_link_preserves_null_trap_fatal_contract(
    tmp_path, monkeypatch,
):
    source = tmp_path / "null_trap_consumer.c"
    source.write_text(
        "void pcc_null_callee_trap(void);\n"
        "int main(void) { pcc_null_callee_trap(); return 77; }\n",
        encoding="utf-8",
    )
    units, base_dir = collect_translation_units(str(source))
    evaluator = CEvaluator(backend="self", target_triple="x86_64-unknown-linux-gnu")
    compiled_units = evaluator.compile_translation_units(units, base_dir=base_dir)
    _check_linux_standalone_link_inputs(
        monkeypatch, evaluator, {"pcc_null_callee_trap"},
    )
    result = evaluator.run_compiled_translation_units_with_system_cc(
        compiled_units, base_dir=base_dir, freestanding_libc=True,
    )
    # The existing platform abort raises SIGABRT, with exit(134) as its
    # fallback. A normal return or a different failure is not this contract.
    assert result.returncode in (-signal.SIGABRT, 134), (result.stdout, result.stderr)
    assert result.stdout == ""
    assert result.stderr == "[NULL_CALL]\n"


def test_c_cli_freestanding_libc_runs_representative_project_consumers(tmp_path):
    sqlite_path = tmp_path / "sqlite-style.bin"
    consumers = {
        "lua": r"""
typedef unsigned long size_t;
void *calloc(size_t, size_t);
void *realloc(void *, size_t);
void free(void *);
void *memcpy(void *, const void *, size_t);
void *memmove(void *, const void *, size_t);
int strcmp(const char *, const char *);

int main(void) {
    char *buffer = (char *)calloc(8, 1);
    if (buffer == (void *)0) return 40;
    memcpy(buffer, "lua", 4);
    buffer = (char *)realloc(buffer, 16);
    if (buffer == (void *)0) return 41;
    memmove(buffer + 4, buffer, 4);
    int ok = strcmp(buffer, "lua") == 0 && strcmp(buffer + 4, "lua") == 0;
    free(buffer);
    return ok ? 0 : 42;
}
""",
        "sqlite": r"""
typedef unsigned long size_t;
typedef void FILE;
int snprintf(char *, size_t, const char *, ...);
FILE *fopen(const char *, const char *);
size_t fwrite(const void *, size_t, size_t, FILE *);
size_t fread(void *, size_t, size_t, FILE *);
int fclose(FILE *);
int remove(const char *);

int main(void) {
    const char *path = __PCC_SQLITE_PATH__;
    char row[16];
    if (snprintf(row, sizeof(row), "%s:%d", "row", 7) != 5) return 50;
    FILE *stream = fopen(path, "wb");
    if (stream == (void *)0) return 51;
    if (fwrite(row, 1, 5, stream) != 5 || fclose(stream) != 0) return 52;
    stream = fopen(path, "rb");
    if (stream == (void *)0) return 53;
    char copy[8] = {0};
    int ok = fread(copy, 1, 5, stream) == 5 && copy[3] == ':' && copy[4] == '7';
    if (fclose(stream) != 0 || remove(path) != 0) return 54;
    return ok ? 0 : 55;
}
""".replace("__PCC_SQLITE_PATH__", json.dumps(str(sqlite_path))),
        "zlib": r"""
typedef unsigned long size_t;
void *memset(void *, int, size_t);
void *memcpy(void *, const void *, size_t);
void *memmove(void *, const void *, size_t);
int memcmp(const void *, const void *, size_t);

int main(void) {
    unsigned char window[32];
    unsigned char expected[8] = {1, 2, 3, 4, 1, 2, 3, 4};
    unsigned char seed[4] = {1, 2, 3, 4};
    memset(window, 0, sizeof(window));
    memcpy(window, seed, sizeof(seed));
    memmove(window + 4, window, sizeof(seed));
    return memcmp(window, expected, sizeof(expected)) == 0 ? 0 : 60;
}
""",
    }

    for name, text in consumers.items():
        source = tmp_path / (name + "_style.c")
        source.write_text(text, encoding="utf-8")
        result = cli_main(["--backend=self", "--freestanding-libc", str(source)])
        assert result == 0, name


def test_c_cli_freestanding_libc_rejects_non_pcc_python_runtime(
    tmp_path, monkeypatch, capsys
):
    source = tmp_path / "main.c"
    source.write_text("int main(void) { return 0; }\n", encoding="utf-8")
    foreign = tmp_path / "foreign_runtime.a"
    foreign.write_bytes(b"!<arch>\n")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(foreign))

    result = cli_main(["--freestanding-libc", str(source)])

    assert result == 1
    assert "requires libpy_runtime_pcc_py.a" in capsys.readouterr().err


def test_c_cli_freestanding_libc_rejects_python_and_emit_only(
    tmp_path, capsys
):
    python_source = tmp_path / "main.py"
    python_source.write_text("print('no')\n", encoding="utf-8")
    c_source = tmp_path / "main.c"
    c_source.write_text("int main(void) { return 0; }\n", encoding="utf-8")

    assert cli_main(["--freestanding-libc", str(python_source)]) == 1
    assert cli_main(
        [
            "--freestanding-libc",
            "--emit-obj",
            str(tmp_path / "main.o"),
            str(c_source),
        ]
    ) == 1

    errors = capsys.readouterr().err
    assert "only valid for C inputs" in errors
    assert "requires a final link/run" in errors


@pytest.mark.pcc_gate(probe=lambda: sys.platform.startswith("linux"))
def test_linux_aarch64_freestanding_archive_uses_owned_object_route(tmp_path, monkeypatch):
    """Model host admission only; all emitted ARM objects and static link are real."""
    from pcc.backend import elf_x86_64 as elf, owned_elf_link
    from tests.freestanding_archive_provider import require_elf_archive_function

    target = "aarch64-unknown-linux-gnu"
    evaluator = CEvaluator(backend="self", target_triple=target)
    with monkeypatch.context() as scope:
        scope.setattr(platform, "machine", lambda: "aarch64")
        def no_system_compiler():
            raise AssertionError("ARM freestanding object route invoked system assembler")
        scope.setattr(evaluator, "_system_cc", no_system_compiler)
        startup, flags, archives = evaluator._freestanding_link_inputs(
            str(tmp_path), enabled=True, timeout=30)
    assert flags == ["-nostdlib", "-static", "-no-pie", "-Wl,-e,_start"]
    assert len(startup) == 3 and len(archives) == 1
    start, thread, _exports = [elf.parse_relocatable(Path(p).read_bytes()) for p in startup]
    assert start.machine == thread.machine == elf.EM_AARCH64
    assert {s.name for s in start.symbols if s.section_index} >= {"_start"}
    assert {s.name for s in thread.symbols if s.section_index} == {"pcc_linux_set_thread_pointer"}
    assert {s.name for s in start.symbols if s.section_index == 0} >= {"pcc_linux_set_thread_pointer"}
    members = elf.read_archive(Path(archives[0]).read_bytes())
    assert tuple(member.name for member in members) == tuple(
        module + ".o" for module in FREESTANDING_C_LIBC_PY_MODULES)
    for member in members:
        assert member.object.machine == elf.EM_AARCH64
    for name in ("pcc_process_call_main", "pcc_process_main_boundary"):
        require_elf_archive_function(
            archives[0], member_name="freestanding_process_main.o",
            symbol_name=name, machine=elf.EM_AARCH64)
    require_elf_archive_function(
        archives[0], member_name="freestanding_runtime_traps.o",
        symbol_name="pcc_null_callee_trap", machine=elf.EM_AARCH64)
    source = tmp_path / "main.c"
    source.write_text("int main(int argc, char **argv) { return argc == 2 && argv[1][0] == 65 ? 0 : 76; }\n")
    units, base = collect_translation_units(str(source))
    compiled = evaluator.compile_translation_units(
        units, base_dir=base, use_compile_cache=False, use_system_cpp=False)
    main = tmp_path / "main.o"
    evaluator._emit_compiled_units_self_backend(compiled, emit_obj=str(main), optimize=False)
    main_object = elf.parse_relocatable(main.read_bytes())
    assert main_object.machine == elf.EM_AARCH64
    roots = {symbol.name for obj in (start, main_object)
             for symbol in obj.symbols if symbol.name and symbol.section_index == 0}
    defined = {symbol.name for obj in (start, main_object)
               for symbol in obj.symbols if symbol.name and symbol.section_index != 0}
    defined.update({"_GLOBAL_OFFSET_TABLE_", "__init_array_start", "__init_array_end",
                    "__fini_array_start", "__fini_array_end"})
    _, unresolved = elf.select_archive_members(members, roots, already_defined=defined)
    assert unresolved == {"pcc_linux_set_thread_pointer"}
    selected = []
    _, unresolved = elf.select_archive_members(
        members, roots, already_defined=defined | {"pcc_linux_set_thread_pointer"},
        selected_names=selected)
    assert not unresolved and "freestanding_process_main.o" in selected
    # The owned linker supplies the exact same thread-pointer owner itself.
    # Never claim a cross-target executable was run on this host.
    result = tmp_path / "static-arm"
    owned_elf_link.link_inputs(target=target, output=str(result),
                               objects=[startup[0], str(main)], archives=archives)
    payload = result.read_bytes()
    assert elf._ELF_HEADER.unpack_from(payload)[2] == elf.EM_AARCH64
    assert elf.parse_static_executable(payload)["tls_segments"] == 1


@pytest.mark.parametrize("target,machine,system", (
    ("aarch64-unknown-linux-gnu", "x86_64", "linux"),
    ("x86_64-unknown-linux-gnu", "aarch64", "linux"),
    ("aarch64-unknown-linux-gnu", "aarch64", "darwin"),
    ("x86_64-unknown-linux-gnu", "x86_64", "win32"),
))
def test_linux_freestanding_system_link_rejects_foreign_host_before_compilation(
    tmp_path, monkeypatch, target, machine, system,
):
    from pcc.frontends.python import pipeline

    evaluator = CEvaluator(backend="self", target_triple=target)
    def unexpected(*args, **kwargs):
        raise AssertionError("foreign host must fail before compilation")
    monkeypatch.setattr(platform, "machine", lambda: machine)
    monkeypatch.setattr(sys, "platform", system)
    monkeypatch.setattr(pipeline, "compile_python", unexpected)
    monkeypatch.setattr(evaluator, "_system_cc", unexpected)
    with pytest.raises(RuntimeError, match="cannot cross-link"):
        evaluator._freestanding_link_inputs(str(tmp_path), enabled=True, timeout=10)


@pytest.mark.pcc_gate(
    unavailable=None
    if sys.platform.startswith("linux") and platform.machine().lower() in {"aarch64", "arm64"}
    else "native AArch64 Linux system-link execution required"
)
def test_linux_aarch64_freestanding_system_link_executes_main_and_errno(tmp_path, monkeypatch):
    """Hosted native execution is mandatory on the actual AArch64 Linux owner."""
    from pcc.backend.elf_x86_64 import EM_AARCH64, parse_relocatable
    from tests.freestanding_archive_provider import require_elf_archive_function

    target = "aarch64-unknown-linux-gnu"
    source = tmp_path / "main_errno.c"
    source.write_text(
        "int *__errno_location(void);\n"
        "int main(int argc, char **argv) { int *p = __errno_location();"
        "if (argc != 2 || argv[1][0] != 65 || *p != 0) return 76;"
        "*p = 42; return *__errno_location() == 42 ? 0 : 77; }\n",
        encoding="utf-8",
    )
    units, base = collect_translation_units(str(source))
    evaluator = CEvaluator(backend="self", target_triple=target)
    compiled = evaluator.compile_translation_units(
        units, base_dir=base, use_system_cpp=False, use_compile_cache=False)
    original = evaluator._freestanding_link_inputs
    witnesses = []

    def observe(tmpdir, *, enabled, timeout):
        startup, flags, archives = original(tmpdir, enabled=enabled, timeout=timeout)
        assert enabled and len(startup) == 3 and len(archives) == 1
        assert all(parse_relocatable(Path(path).read_bytes()).machine == EM_AARCH64
                   for path in startup)
        for member, symbol in (
            ("freestanding_process_main.o", "pcc_process_call_main"),
            ("freestanding_errno.o", "pcc_errno_location"),
            ("freestanding_runtime_traps.o", "pcc_null_callee_trap"),
        ):
            witnesses.append(require_elf_archive_function(
                archives[0], member_name=member, symbol_name=symbol, machine=EM_AARCH64))
        return startup, flags, archives

    monkeypatch.setattr(evaluator, "_freestanding_link_inputs", observe)
    link_map = tmp_path / "native-arm.map"
    result = evaluator.run_compiled_translation_units_with_system_cc(
        compiled, base_dir=base, prog_args=["A"], freestanding_libc=True,
        link_args=["-Wl,-Map," + str(link_map)],
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
    assert len(witnesses) == 3
    ownership = link_map.read_text(encoding="utf-8")
    assert "libpcc_freestanding_c.a(freestanding_process_main.o)" in ownership
    assert "libpcc_freestanding_c.a(freestanding_errno.o)" in ownership
    assert "freestanding_thread_pointer.o" in ownership
    assert "libpy_runtime_pcc_py.a" not in ownership and "libc.a" not in ownership


def _stock_numpy_meson_prototype_template():
    # Read the actual pinned vendored Meson prototype probe, including its
    # stub rejection. No guessed configuration or substitute declaration.
    numpy = Path(__file__).resolve().parents[2] / "projects/numpy-2.4.4"
    clike = numpy / "vendored-meson/meson/mesonbuild/compilers/mixins/clike.py"
    tree = ast.parse(clike.read_bytes(), filename=str(clike))
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef)
               and node.name == "CLikeCompiler")
    methods = {node.name: node for node in cls.body if isinstance(node, ast.FunctionDef)}
    def literal(method, name):
        assignments = [node.value for node in methods[method].body
                       if isinstance(node, ast.Assign) and len(node.targets) == 1
                       and isinstance(node.targets[0], ast.Name) and node.targets[0].id == name]
        assert len(assignments) == 1
        return ast.literal_eval(assignments[0])
    return (literal("_have_prototype_templ", "head")
            + literal("has_function", "stubs_fail")
            + literal("_have_prototype_templ", "main"))


@pytest.mark.pcc_gate(
    unavailable=None
    if sys.platform.startswith("linux")
    and platform.machine().lower() in {"x86_64", "amd64"}
    else "the standalone system-cc freestanding archive requires Linux x86_64"
)
def test_linux_freestanding_system_link_runs_strtoll_and_strtoull(tmp_path, monkeypatch):
    from pcc.backend.elf_x86_64 import EM_X86_64, parse_relocatable
    from tests.freestanding_archive_provider import require_elf_archive_function

    numpy = Path(__file__).resolve().parents[2] / "projects/numpy-2.4.4"
    assert "foreach func: ['strtoll', 'strtoull']" in (numpy / "numpy/_core/meson.build").read_text()
    template = _stock_numpy_meson_prototype_template()
    evaluator = CEvaluator(backend="self", target_triple="x86_64-unknown-linux-gnu")
    monkeypatch.setenv("PCC_SELF_OBJ", "pcc")
    probes = []
    for symbol in ("strtoll", "strtoull"):
        source = tmp_path / (symbol + "-meson.c")
        source.write_text(template.format(prefix="#include <stdlib.h>", func=symbol), encoding="utf-8")
        units, directory = collect_translation_units(str(source))
        compiled = evaluator.compile_translation_units(
            units, base_dir=directory, use_compile_cache=False, use_system_cpp=False)
        obj_path = tmp_path / (symbol + "-meson.o")
        evaluator.emit_compiled_units(compiled, emit_obj=str(obj_path), optimize=False)
        obj = parse_relocatable(obj_path.read_bytes())
        assert obj.machine == EM_X86_64
        assert any(s.name == symbol and s.section_index == 0 for s in obj.symbols), symbol
        probes.append((symbol, obj_path))

    source = tmp_path / "long_long_consumer.c"
    source.write_text(r"""
#include <stdlib.h>
#include <errno.h>
long strtol(const char *, char **, int);
unsigned long strtoul(const char *, char **, int);

int main(void) {
    char *end;
    const char *signed_hex = " \t-0x2a!";
    const char *prefix = "0x";
    const char *no_digits = " +";
    const char *positive_overflow = "9223372036854775808x";
    const char *negative_overflow = "-9223372036854775809!";
    const char *signed_min = "-9223372036854775808";
    const char *unsigned_max = "18446744073709551615";
    const char *unsigned_overflow = "18446744073709551616x";
    int *error = __errno_location();
    if (sizeof(long long) != 8 || sizeof(unsigned long long) != 8) return 1;
    *error = 123;
    if (strtoll(signed_hex, &end, 0) != -42 || *end != '!' || *error != 123) return 2;
    if (strtoll("z", &end, 36) != 35 || *end != 0) return 3;
    if (strtoll(prefix, &end, 0) != 0 || end != prefix + 1) return 4;
    if (strtoll(no_digits, &end, 10) != 0 || end != no_digits) return 5;
    if (strtoll(signed_min, &end, 10) != (-9223372036854775807LL - 1) || *end != 0 || *error != 123) return 6;
    if (strtoll(positive_overflow, &end, 10) != 9223372036854775807LL || *end != 'x' || *error != ERANGE) return 7;
    *error = 0;
    if (strtoll(negative_overflow, &end, 10) != (-9223372036854775807LL - 1) || *end != '!' || *error != ERANGE) return 8;
    *error = 123;
    if (strtoull(unsigned_max, &end, 10) != 18446744073709551615ULL || *end != 0 || *error != 123) return 9;
    if (strtoull(unsigned_overflow, &end, 10) != 18446744073709551615ULL || *end != 'x' || *error != ERANGE) return 10;
    *error = 123;
    if (strtoull("-2", &end, 10) != 18446744073709551614ULL || *end != 0 || *error != 123) return 11;
    if (strtoull("0xff", 0, 16) != 255 || *error != 123) return 12;
    if (strtoll("10", &end, 1) != 0 || end[0] != '1' || *error != EINVAL) return 13;
    *error = 0;
    if (strtoull("10", &end, 37) != 0 || end[0] != '1' || *error != EINVAL) return 14;
    *error = 123;
    if (strtol(signed_hex, &end, 0) != -42 || *end != '!' || *error != 123) return 15;
    if (strtoul(unsigned_max, &end, 10) != 18446744073709551615ULL || *end != 0 || *error != 123) return 16;
    return 0;
}
""", encoding="utf-8")
    units, directory = collect_translation_units(str(source))
    compiled = evaluator.compile_translation_units(
        units, base_dir=directory, use_compile_cache=False, use_system_cpp=False)
    original = evaluator._freestanding_link_inputs
    witnesses = []
    def observe(tmpdir, *, enabled, timeout):
        startup, flags, archives = original(tmpdir, enabled=enabled, timeout=timeout)
        assert enabled and len(archives) == 1
        assert Path(archives[0]).name == "libpcc_freestanding_c.a"
        for symbol in ("strtol", "strtoul", "strtoll", "strtoull"):
            witnesses.append(require_elf_archive_function(
                archives[0], member_name="freestanding_strtoint.o",
                symbol_name=symbol, machine=EM_X86_64))
        # The actual Meson probes are link-only; their address-derived
        # return value is intentionally not executed or judged.
        for symbol, obj_path in probes:
            product = tmp_path / (symbol + "-meson")
            map_path = tmp_path / (symbol + "-meson.map")
            link = subprocess.run([evaluator._system_cc(), str(obj_path), *startup,
                                   "-o", str(product), *flags,
                                   "-Wl,-Map," + str(map_path), *archives],
                                  capture_output=True, text=True, timeout=timeout)
            assert link.returncode == 0, (link.stdout, link.stderr)
            assert product.read_bytes()[:4] == b"\x7fELF"
            ownership = map_path.read_text(encoding="utf-8")
            assert re.search(r"libpcc_freestanding_c\.a\(freestanding_strtoint\.o\)\s+\S+ \(" + symbol + r"\)", ownership)
            assert "libpy_runtime_pcc_py.a" not in ownership and "libc.a" not in ownership
        return startup, flags, archives
    monkeypatch.setattr(evaluator, "_freestanding_link_inputs", observe)
    map_path = tmp_path / "long-long-consumer.map"
    result = evaluator.run_compiled_translation_units_with_system_cc(
        compiled, base_dir=directory, optimize=False, freestanding_libc=True,
        link_args=["-Wl,-Map," + str(map_path)],
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
    assert len(witnesses) == 4
    assert len({witness["member_sha256"] for witness in witnesses}) == 1
    ownership = map_path.read_text(encoding="utf-8")
    assert "libpcc_freestanding_c.a(freestanding_strtoint.o)" in ownership
    assert "libpy_runtime_pcc_py.a" not in ownership and "libc.a" not in ownership

@pytest.mark.pcc_gate(
    unavailable=None
    if sys.platform.startswith("linux")
    and platform.machine().lower() in {"x86_64", "amd64"}
    else "the standalone system-cc freestanding archive requires Linux x86_64"
)
def test_linux_freestanding_system_link_runs_trunc_and_copysign(tmp_path, monkeypatch):
    from pcc.backend.elf_x86_64 import EM_X86_64, parse_relocatable
    from tests.freestanding_archive_provider import require_elf_archive_function

    numpy = Path(__file__).resolve().parents[2] / "projects/numpy-2.4.4"
    stock = (numpy / "numpy/_core/meson.build").read_text()
    mandatory = re.search(r"mandatory_math_funcs[ ]*=[ ]*\[(.*?)\]", stock, re.S)
    assert mandatory is not None
    assert all(repr(name) in mandatory.group(1) for name in ("trunc", "copysign"))
    template = _stock_numpy_meson_prototype_template()

    evaluator = CEvaluator(backend="self", target_triple="x86_64-unknown-linux-gnu")
    monkeypatch.setenv("PCC_SELF_OBJ", "pcc")
    probes = []
    for symbol in ("trunc", "copysign"):
        source = tmp_path / (symbol + "-meson.c")
        source.write_text(template.format(prefix="#include <math.h>", func=symbol), encoding="utf-8")
        units, directory = collect_translation_units(str(source))
        compiled = evaluator.compile_translation_units(
            units, base_dir=directory, use_compile_cache=False, use_system_cpp=False)
        obj_path = tmp_path / (symbol + "-meson.o")
        evaluator.emit_compiled_units(compiled, emit_obj=str(obj_path), optimize=False)
        obj = parse_relocatable(obj_path.read_bytes())
        assert obj.machine == EM_X86_64
        assert any(s.name == symbol and s.section_index == 0 for s in obj.symbols), symbol
        probes.append((symbol, obj_path))

    source = tmp_path / "binary64_consumer.c"
    source.write_text(r"""
#include <math.h>
#include <errno.h>
int main(void) {
    int *error = __errno_location();
    *error = 123;
    if (trunc(3.75) != 3.0 || trunc(-3.75) != -3.0) return 1;
    if (trunc(-0.25) != 0.0 || !signbit(trunc(-0.25))) return 2;
    if (signbit(trunc(0.25)) || !signbit(trunc(-0.0))) return 3;
    if (trunc(4503599627370495.5) != 4503599627370495.0) return 4;
    if (copysign(3.5, -0.0) != -3.5 || copysign(-3.5, 0.0) != 3.5) return 5;
    if (!signbit(copysign(0.0, -1.0)) || signbit(copysign(-0.0, 1.0))) return 6;
    if (*error != 123) return 7;
    return 0;
}
""", encoding="utf-8")
    units, directory = collect_translation_units(str(source))
    compiled = evaluator.compile_translation_units(
        units, base_dir=directory, use_compile_cache=False, use_system_cpp=False)
    original = evaluator._freestanding_link_inputs
    witnesses = []
    def observe(tmpdir, *, enabled, timeout):
        startup, flags, archives = original(tmpdir, enabled=enabled, timeout=timeout)
        assert enabled and len(archives) == 1
        assert Path(archives[0]).name == "libpcc_freestanding_c.a"
        for symbol in ("trunc", "copysign"):
            witnesses.append(require_elf_archive_function(
                archives[0], member_name="freestanding_libc_numeric.o",
                symbol_name=symbol, machine=EM_X86_64))
        for symbol, obj_path in probes:
            product = tmp_path / (symbol + "-meson")
            map_path = tmp_path / (symbol + "-meson.map")
            link = subprocess.run([evaluator._system_cc(), str(obj_path), *startup,
                                   "-o", str(product), *flags,
                                   "-Wl,-Map," + str(map_path), *archives],
                                  capture_output=True, text=True, timeout=timeout)
            assert link.returncode == 0, (link.stdout, link.stderr)
            assert product.read_bytes()[:4] == b"\x7fELF"
            ownership = map_path.read_text(encoding="utf-8")
            assert re.search(r"libpcc_freestanding_c\.a\(freestanding_libc_numeric\.o\)\s+\S+ \(" + symbol + r"\)", ownership)
            assert "libpy_runtime_pcc_py.a" not in ownership and "libc.a" not in ownership
        return startup, flags, archives
    monkeypatch.setattr(evaluator, "_freestanding_link_inputs", observe)
    map_path = tmp_path / "binary64-consumer.map"
    result = evaluator.run_compiled_translation_units_with_system_cc(
        compiled, base_dir=directory, optimize=False, freestanding_libc=True,
        link_args=["-Wl,-Map," + str(map_path)],
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
    assert len(witnesses) == 2
    assert witnesses[0]["member_sha256"] == witnesses[1]["member_sha256"]
    ownership = map_path.read_text(encoding="utf-8")
    assert "libpcc_freestanding_c.a(freestanding_libc_numeric.o)" in ownership
    assert "libpy_runtime_pcc_py.a" not in ownership and "libc.a" not in ownership

@pytest.mark.pcc_gate(
    unavailable=None
    if sys.platform.startswith("linux")
    and platform.machine().lower() in {"x86_64", "amd64"}
    else "the standalone system-cc freestanding archive requires Linux x86_64"
)
def test_linux_freestanding_system_link_runs_modf_and_frexp(tmp_path, monkeypatch):
    from pcc.backend.elf_x86_64 import EM_X86_64, parse_relocatable
    from tests.freestanding_archive_provider import require_elf_archive_function

    numpy = Path(__file__).resolve().parents[2] / "projects/numpy-2.4.4"
    stock = (numpy / "numpy/_core/meson.build").read_text()
    mandatory = re.search(r"mandatory_math_funcs[ ]*=[ ]*\[(.*?)\]", stock, re.S)
    assert mandatory is not None
    assert all(repr(name) in mandatory.group(1) for name in ("modf", "frexp"))
    template = _stock_numpy_meson_prototype_template()

    evaluator = CEvaluator(backend="self", target_triple="x86_64-unknown-linux-gnu")
    monkeypatch.setenv("PCC_SELF_OBJ", "pcc")
    probes = []
    for symbol in ("modf", "frexp"):
        source = tmp_path / (symbol + "-meson.c")
        source.write_text(template.format(prefix="#include <math.h>", func=symbol), encoding="utf-8")
        units, directory = collect_translation_units(str(source))
        compiled = evaluator.compile_translation_units(
            units, base_dir=directory, use_compile_cache=False, use_system_cpp=False)
        obj_path = tmp_path / (symbol + "-meson.o")
        evaluator.emit_compiled_units(compiled, emit_obj=str(obj_path), optimize=False)
        obj = parse_relocatable(obj_path.read_bytes())
        assert obj.machine == EM_X86_64
        assert any(s.name == symbol and s.section_index == 0 for s in obj.symbols), symbol
        probes.append((symbol, obj_path))

    source = tmp_path / "pointer_consumer.c"
    source.write_text(r"""
#include <math.h>
#include <errno.h>
int main(void) {
    int *error = __errno_location();
    *error = 123;
    struct { int before; int exp; int after; } slots = {17, 99, 23};
    double whole = 0.0;
    if (frexp(8.0, &slots.exp) != 0.5 || slots.exp != 4) return 1;
    if (slots.before != 17 || slots.after != 23) return 2;
    if (frexp(-0.125, &slots.exp) != -0.5 || slots.exp != -2) return 3;
    if (frexp(-0.0, &slots.exp) != 0 || slots.exp != 0) return 4;
    if (modf(-3.75, &whole) != -0.75 || whole != -3.0) return 5;
    if (modf(-4.0, &whole) != 0.0 || !signbit(modf(-4.0, &whole))) return 6;
    whole = -0.25;
    if (modf(whole, &whole) != -0.25 || !signbit(whole)) return 7;
    if (*error != 123) return 8;
    return 0;
}
""", encoding="utf-8")
    units, directory = collect_translation_units(str(source))
    compiled = evaluator.compile_translation_units(
        units, base_dir=directory, use_compile_cache=False, use_system_cpp=False)
    original = evaluator._freestanding_link_inputs
    witnesses = []
    def observe(tmpdir, *, enabled, timeout):
        startup, flags, archives = original(tmpdir, enabled=enabled, timeout=timeout)
        assert enabled and len(archives) == 1
        assert Path(archives[0]).name == "libpcc_freestanding_c.a"
        for symbol in ("modf", "frexp"):
            witnesses.append(require_elf_archive_function(
                archives[0], member_name="freestanding_libc_numeric.o",
                symbol_name=symbol, machine=EM_X86_64))
        for symbol, obj_path in probes:
            product = tmp_path / (symbol + "-meson")
            map_path = tmp_path / (symbol + "-meson.map")
            link = subprocess.run([evaluator._system_cc(), str(obj_path), *startup,
                                   "-o", str(product), *flags,
                                   "-Wl,-Map," + str(map_path), *archives],
                                  capture_output=True, text=True, timeout=timeout)
            assert link.returncode == 0, (link.stdout, link.stderr)
            assert product.read_bytes()[:4] == b"\x7fELF"
            ownership = map_path.read_text(encoding="utf-8")
            assert re.search(r"libpcc_freestanding_c\.a\(freestanding_libc_numeric\.o\)\s+\S+ \(" + symbol + r"\)", ownership)
            assert "libpy_runtime_pcc_py.a" not in ownership and "libc.a" not in ownership
        return startup, flags, archives
    monkeypatch.setattr(evaluator, "_freestanding_link_inputs", observe)
    map_path = tmp_path / "pointer-consumer.map"
    result = evaluator.run_compiled_translation_units_with_system_cc(
        compiled, base_dir=directory, optimize=False, freestanding_libc=True,
        link_args=["-Wl,-Map," + str(map_path)],
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
    assert len(witnesses) == 2
    assert witnesses[0]["member_sha256"] == witnesses[1]["member_sha256"]
    ownership = map_path.read_text(encoding="utf-8")
    assert "libpcc_freestanding_c.a(freestanding_libc_numeric.o)" in ownership
    assert "libpy_runtime_pcc_py.a" not in ownership and "libc.a" not in ownership

@pytest.mark.pcc_gate(
    unavailable=None
    if sys.platform.startswith("linux")
    and platform.machine().lower() in {"x86_64", "amd64"}
    else "the standalone system-cc freestanding archive requires Linux x86_64"
)
def test_linux_freestanding_system_link_runs_ldexp(tmp_path, monkeypatch):
    from pcc.backend.elf_x86_64 import EM_X86_64, parse_relocatable
    from tests.freestanding_archive_provider import require_elf_archive_function

    numpy = Path(__file__).resolve().parents[2] / "projects/numpy-2.4.4"
    stock = (numpy / "numpy/_core/meson.build").read_text()
    mandatory = re.search(r"mandatory_math_funcs[ ]*=[ ]*\[(.*?)\]", stock, re.S)
    assert mandatory is not None
    assert all(repr(name) in mandatory.group(1) for name in ("ldexp",))
    template = _stock_numpy_meson_prototype_template()

    evaluator = CEvaluator(backend="self", target_triple="x86_64-unknown-linux-gnu")
    monkeypatch.setenv("PCC_SELF_OBJ", "pcc")
    probes = []
    for symbol in ("ldexp",):
        source = tmp_path / (symbol + "-meson.c")
        source.write_text(template.format(prefix="#include <math.h>", func=symbol), encoding="utf-8")
        units, directory = collect_translation_units(str(source))
        compiled = evaluator.compile_translation_units(
            units, base_dir=directory, use_compile_cache=False, use_system_cpp=False)
        obj_path = tmp_path / (symbol + "-meson.o")
        evaluator.emit_compiled_units(compiled, emit_obj=str(obj_path), optimize=False)
        obj = parse_relocatable(obj_path.read_bytes())
        assert obj.machine == EM_X86_64
        assert any(s.name == symbol and s.section_index == 0 for s in obj.symbols), symbol
        probes.append((symbol, obj_path))

    source = tmp_path / "ldexp_consumer.c"
    source.write_text(r"""
#include <math.h>
#include <errno.h>
int main(void) {
    int *error = __errno_location();
    *error = 123;
    if (ldexp(0.5, 4) != 8.0 || ldexp(-0.5, -2) != -0.125) return 1;
    if (ldexp(1.0, -1074) != 0x1p-1074 || *error != 123) return 2;
    if (ldexp(-0.0, 2147483647) != 0.0 || !signbit(ldexp(-0.0, 2147483647))) return 3;
    if (ldexp(1.0, -2147483647 - 1) != 0.0 || *error != ERANGE) return 4;
    *error = 123;
    if (!isinf(ldexp(-1.0, 2147483647)) || *error != ERANGE) return 5;
    return 0;
}
""", encoding="utf-8")
    units, directory = collect_translation_units(str(source))
    compiled = evaluator.compile_translation_units(
        units, base_dir=directory, use_compile_cache=False, use_system_cpp=False)
    original = evaluator._freestanding_link_inputs
    witnesses = []
    def observe(tmpdir, *, enabled, timeout):
        startup, flags, archives = original(tmpdir, enabled=enabled, timeout=timeout)
        assert enabled and len(archives) == 1
        assert Path(archives[0]).name == "libpcc_freestanding_c.a"
        for symbol in ("ldexp",):
            witnesses.append(require_elf_archive_function(
                archives[0], member_name="freestanding_libc_numeric.o",
                symbol_name=symbol, machine=EM_X86_64))
        for symbol, obj_path in probes:
            product = tmp_path / (symbol + "-meson")
            map_path = tmp_path / (symbol + "-meson.map")
            link = subprocess.run([evaluator._system_cc(), str(obj_path), *startup,
                                   "-o", str(product), *flags,
                                   "-Wl,-Map," + str(map_path), *archives],
                                  capture_output=True, text=True, timeout=timeout)
            assert link.returncode == 0, (link.stdout, link.stderr)
            assert product.read_bytes()[:4] == b"\x7fELF"
            ownership = map_path.read_text(encoding="utf-8")
            assert re.search(r"libpcc_freestanding_c\.a\(freestanding_libc_numeric\.o\)\s+\S+ \(" + symbol + r"\)", ownership)
            assert "libpy_runtime_pcc_py.a" not in ownership and "libc.a" not in ownership
        return startup, flags, archives
    monkeypatch.setattr(evaluator, "_freestanding_link_inputs", observe)
    map_path = tmp_path / "ldexp-consumer.map"
    result = evaluator.run_compiled_translation_units_with_system_cc(
        compiled, base_dir=directory, optimize=False, freestanding_libc=True,
        link_args=["-Wl,-Map," + str(map_path)],
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
    assert len(witnesses) == 1
    ownership = map_path.read_text(encoding="utf-8")
    assert "libpcc_freestanding_c.a(freestanding_libc_numeric.o)" in ownership
    assert "libpy_runtime_pcc_py.a" not in ownership and "libc.a" not in ownership

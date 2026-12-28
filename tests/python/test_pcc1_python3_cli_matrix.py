"""Focused python3-style CLI contract for the bootstrap pcc1 entry."""

from __future__ import annotations

import io
import os
from pathlib import Path
import subprocess
import sys

import pytest

from tests.owned_c_execution import compile_owned_c_with_runtime, run_c_build


def _fake_execution(monkeypatch, tmp_path: Path):
    import pcc.driver.cli_bootstrap as cli

    compile_calls: list[tuple[str, str]] = []
    run_calls: list[list[str]] = []
    scratch = tmp_path / "inline"

    def observed(path, output, **_kwargs):
        compile_calls.append((str(path), str(output)))
        return None

    def run(command):
        run_calls.append(list(command))
        return 0

    def make_temp(_prefix):
        scratch.mkdir(parents=True, exist_ok=True)
        return str(scratch)

    monkeypatch.setattr(cli, "_observed_compile_python", observed)
    monkeypatch.setattr(cli, "_run_program", run)
    monkeypatch.setattr(cli, "_make_bootstrap_run_tempdir", make_temp)
    monkeypatch.setattr(cli, "_remove_bootstrap_run_tempdir", lambda _path: None)
    monkeypatch.setenv("PCC_DISABLE_PY_RUN_CACHE", "1")
    return cli, compile_calls, run_calls, scratch


def test_parser_keeps_script_arguments_and_post_path_separator():
    from pcc.driver.cli_bootstrap import parse_bootstrap_cli_args

    parsed, status, error = parse_bootstrap_cli_args(
        ["--backend=self", "program.py", "--", "-x", "value"]
    )

    assert (status, error) == (0, None)
    assert parsed is not None
    assert parsed[0] == "program.py"
    assert parsed[7] == ["-x", "value"]
    assert parsed[-3:] == ("text", None, False)


def test_script_runner_publishes_source_argv0_and_program_arguments(
    monkeypatch, tmp_path, capsys
):
    cli, compile_calls, run_calls, _scratch = _fake_execution(
        monkeypatch, tmp_path
    )
    source = tmp_path / "program.py"
    source.write_text("print('ok')\n", encoding="utf-8")

    assert cli.bootstrap_cli_main([str(source), "left", "right"]) == 0
    assert len(compile_calls) == 1
    command = run_calls[-1]
    assert command[1:] == [
        cli._PYTHON_ARGV0_MARKER,
        "script",
        str(source),
        "left",
        "right",
    ]
    assert capsys.readouterr().err == ""


def test_command_mode_materializes_source_and_uses_cpython_argv0(
    monkeypatch, tmp_path
):
    cli, compile_calls, run_calls, scratch = _fake_execution(monkeypatch, tmp_path)

    assert cli.bootstrap_cli_main(
        ["-c", "import sys; print(sys.argv)", "arg"]
    ) == 0

    assert len(compile_calls) == 1
    materialized = Path(compile_calls[0][0])
    assert materialized == scratch / "__pcc_command__.py"
    assert materialized.read_text(encoding="utf-8").endswith("\n")
    assert run_calls[-1][1:] == [
        cli._PYTHON_ARGV0_MARKER,
        "command",
        "-c",
        "arg",
    ]


def test_stdin_mode_materializes_all_input_and_uses_dash_argv0(
    monkeypatch, tmp_path
):
    cli, compile_calls, run_calls, scratch = _fake_execution(monkeypatch, tmp_path)
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO("x = 1\nprint(x)\n"))

    assert cli.bootstrap_cli_main(["-", "tail"]) == 0

    assert Path(compile_calls[0][0]) == scratch / "__pcc_stdin__.py"
    assert (scratch / "__pcc_stdin__.py").read_text(encoding="utf-8") == (
        "x = 1\nprint(x)\n"
    )
    assert run_calls[-1][1:] == [
        cli._PYTHON_ARGV0_MARKER,
        "stdin",
        "-",
        "tail",
    ]


@pytest.mark.parametrize("args,argv0", [([], ""), (["--"], ""), (["-"], "-")])
def test_redirected_stdin_distinguishes_implicit_and_explicit_source(
    monkeypatch, tmp_path, args, argv0,
):
    cli, _, calls, scratch = _fake_execution(monkeypatch, tmp_path)
    source = "import sys\nprint(sys.argv)\n"
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO(source))
    assert cli.bootstrap_cli_main(args) == 0
    assert (scratch / "__pcc_stdin__.py").read_text(encoding="utf-8") == source
    assert calls[-1][1:] == [cli._PYTHON_ARGV0_MARKER, "stdin", argv0]
    assert cli.bootstrap_cli_main(args) == 0  # EOF
    assert len(calls) == 1


@pytest.mark.parametrize("entry", ["command", "stdin", "module"])
def test_python_request_keeps_compiler_option_names_as_program_arguments(
    monkeypatch, tmp_path, entry,
):
    cli, compiled, calls, _ = _fake_execution(monkeypatch, tmp_path)
    source = "if True:\n    print(42)\n"
    args = ["--help", "--no-cache", "-o", "file", "--", "two words"]
    if entry == "command":
        request = ["-c", "  if True:\n      print(42)\n"]
    elif entry == "stdin":
        request = ["-"]
        monkeypatch.setattr(cli.sys, "stdin", io.StringIO(source))
    else:
        module = tmp_path / "entry.py"
        module.write_text(source, encoding="utf-8")
        monkeypatch.setattr(cli, "_find_module_entry_source", lambda name: (str(module), None))
        request = ["-m", "entry"]
    assert cli.bootstrap_cli_main(request + args) == 0
    assert len(compiled) == len(calls) == 1
    assert Path(compiled[0][0]).read_text(encoding="utf-8") == source
    assert calls[0][4:] == args


def test_no_argument_interactive_request_fails_closed_without_compilation(
    monkeypatch, capsys
):
    import pcc.driver.cli_bootstrap as cli

    class Terminal(io.StringIO):
        def isatty(self):
            return True

    monkeypatch.setattr(cli.sys, "stdin", Terminal())
    monkeypatch.setattr(
        cli,
        "_observed_compile_python",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("interactive request must not compile or delegate")
        ),
    )

    assert cli.bootstrap_cli_main([]) == 2
    error = capsys.readouterr().err
    assert "PCC-CPY-UNSUPPORTED-L3-TOOLING-INTERACTIVE-REPL" in error
    assert "did not invoke CPython" not in error  # no claim of an invocation


def test_script_exit_status_is_preserved(monkeypatch, tmp_path):
    cli, _compile_calls, _run_calls, _scratch = _fake_execution(
        monkeypatch, tmp_path
    )
    source = tmp_path / "exit_seven.py"
    source.write_text("raise SystemExit(7)\n", encoding="utf-8")

    monkeypatch.setattr(cli, "_run_program", lambda command: 7 if cli._PYTHON_ARGV0_MARKER in command else 0)
    assert cli.bootstrap_cli_main([str(source)]) == 7


def test_runtime_strips_private_logical_argv_envelope(tmp_path, pcc_runtime_archive):
    repo = Path(__file__).resolve().parents[2]
    harness = tmp_path / "argv_contract.c"
    executable = tmp_path / "argv_contract"
    harness.write_text(
        '#include "py_runtime.h"\n'
        "#include <stdio.h>\n"
        "int main(void) {\n"
        "  const char *items[] = {\"artifact\", "
        "\"--pcc-internal-python-argv0-v1\", \"command\", \"-c\", "
        "\"left\", \"right\"};\n"
        "  py_set_program_args(6, items);\n"
        '  printf("%lld:%s:%s:%s:%s:%d\\n", (long long)py_program_argc(),\n'
        "         py_program_argv(0), py_program_argv(1), py_program_argv(2),\n"
        "         py_program_executable(), (int)py_program_mode());\n"
        "  const char *unknown[] = {\"artifact\", "
        "\"--pcc-internal-python-argv0-v1\", \"future-mode\", \"logical\"};\n"
        "  py_set_program_args(4, unknown);\n"
        '  printf("%lld:%s:%s:%d\\n", (long long)py_program_argc(),\n'
        "         py_program_argv(0), py_program_argv(1), "
        "(int)py_program_mode());\n"
        "  return 0;\n"
        "}\n",
        encoding="utf-8",
    )
    run_c_build(
        [
            "cc",
            "-std=c11",
            "-I",
            str(repo / "pcc" / "runtime" / "include"),
            str(harness),
            str(pcc_runtime_archive),
            "-lm",
            "-o",
            str(executable),
        ],
        check=True,
        timeout=30,
    )
    result = subprocess.run(
        [str(executable)], capture_output=True, text=True, check=True, timeout=10
    )
    assert result.stdout == (
        "3:-c:left:right:artifact:3\n"
        "4:artifact:--pcc-internal-python-argv0-v1:0\n"
    )


def test_native_launcher_name_is_distinct_from_image_and_script(monkeypatch):
    from types import SimpleNamespace
    from pcc.driver import cli_bootstrap as cli, cli_core, python_program

    assert cli._python_program_command is cli_core._python_program_command is python_program.script_command
    runner = SimpleNamespace(implementation=SimpleNamespace(name="pcc"), executable="/bin/pcc1")
    monkeypatch.setattr(python_program, "sys", runner)
    for mode in ("command", "stdin", "script", "module=tool"):
        assert cli._python_program_command("/cache/app", mode, "a.py", ["x"]) == [
            "/cache/app", "--pcc-internal-python-argv0-v2", mode, "/bin/pcc1", "a.py", "x",
        ]
    runner.implementation.name = "cpython"
    assert cli._python_program_command("/cache/app", "script", "a.py", []) == [
        "/cache/app", "--pcc-internal-python-argv0-v1", "script", "a.py",
    ]


def test_runtime_validates_native_launcher_before_consuming_it(tmp_path, pcc_runtime_archive):
    source = tmp_path / "launch.c"
    source.write_text(r"""
#include "py_runtime.h"
#include <stdio.h>

static void read_args(int argc, const char **argv) {
    py_set_program_args(argc, argv);
    const char *module = py_program_module();
    printf("%lld %d %s %s %s\n", (long long)py_program_argc(), py_program_mode(),
           py_program_executable(), py_program_argv(0), module ? module : "-");
}

int main(void) {
    const char *start[] = {"cache", "--pcc-internal-python-argv0-v2",
                           "module=tool", "/bin/pcc1", "tool.py", "arg"};
    read_args(6, start);
    read_args(4, start);
    start[2] = "other";
    read_args(6, start);
    start[2] = "script";
    start[3] = "";
    read_args(6, start);
    start[3] = "/bin/pcc1";
    read_args(5, start);
    read_args(1, start);
    return 0;
}
""")
    binary = compile_owned_c_with_runtime(source, tmp_path / "launch", runtime_archive=pcc_runtime_archive)
    proc = subprocess.run([str(binary)], capture_output=True, text=True, timeout=15)
    assert (proc.returncode, proc.stderr) == (0, "")
    assert proc.stdout.splitlines() == [
        "2 2 /bin/pcc1 tool.py tool",
        "4 0 cache cache -",
        "6 0 cache cache -",
        "6 0 cache cache -",
        "1 1 /bin/pcc1 tool.py -",
        "1 0 cache cache -",
    ]


def test_runtime_port_validates_mode_and_invokes_program_args_hook():
    root = Path(__file__).resolve().parents[2]
    source = (root / "pcc/runtime/py/py_process.py").read_text(
        encoding="utf-8"
    )
    assert "if mode_value != 0:" in source
    assert "call_void_ptr0(hook)" in source


def test_module_tooling_requests_have_stable_no_cpython_diagnostics(
    monkeypatch, capsys
):
    import pcc.driver.cli_bootstrap as cli

    monkeypatch.setattr(
        cli,
        "_run_compiled_python_module_from_pcc1",
        lambda *_args: (_ for _ in ()).throw(
            AssertionError("unsupported tooling must not compile")
        ),
    )
    for module, code in (
        ("pdb", "PCC-CPY-UNSUPPORTED-L3-TOOLING-DEBUGGER"),
        ("cProfile", "PCC-CPY-UNSUPPORTED-L3-TOOLING-PROFILER"),
        ("coverage", "PCC-CPY-UNSUPPORTED-L3-TOOLING-COVERAGE"),
    ):
        assert cli._run_python_module_from_pcc1(["-m", module]) == 2
        assert code in capsys.readouterr().err


def test_module_runner_reuses_cached_script_pipeline_with_module_argv0(
    monkeypatch, tmp_path
):
    import pcc.driver.cli_bootstrap as cli

    source = tmp_path / "pkg" / "__main__.py"
    source.parent.mkdir()
    source.write_text("print('module')\n", encoding="utf-8")
    calls: list[tuple[list[str], dict[str, str]]] = []

    monkeypatch.setattr(cli, "_find_module_entry_source", lambda _name: (str(source), None))
    monkeypatch.setattr(cli, "_bootstrap_cli_main_impl", lambda argv, **kwargs: (
        calls.append((list(argv), dict(kwargs))) or 7
    ))

    assert cli._run_compiled_python_module_from_pcc1("pkg", ["tail"]) == 7
    assert calls == [
        (
            [str(source), "--", "tail"],
            {"_logical_argv0": str(source), "_module_name": "pkg.__main__"},
        )
    ]


def test_command_restart_keeps_original_mode_before_materialization(
    monkeypatch,
):
    import pcc.driver.cli_bootstrap as cli

    seen: list[list[str]] = []
    monkeypatch.setattr(
        cli, "apply_locked_environment_resource_defaults", lambda: {"jobs": "2"}
    )
    monkeypatch.setattr(
        cli,
        "_restart_with_locked_environment_defaults",
        lambda argv, _defaults: (seen.append(list(argv)) or 23),
    )
    monkeypatch.setattr(
        cli,
        "_run_inline_python_request",
        lambda *_a, **_k: (_ for _ in ()).throw(
            AssertionError("restart must happen before source materialization")
        ),
    )

    assert cli.bootstrap_cli_main(["-c", "print(1)", "tail"]) == 23
    assert seen == [["-c", "print(1)", "tail"]]


def test_implicit_stdin_restart_happens_before_reading_the_pipe(monkeypatch):
    import pcc.driver.cli_bootstrap as cli

    source = io.StringIO("print(7)\n")
    monkeypatch.setattr(cli.sys, "stdin", source)
    monkeypatch.setattr(cli, "apply_locked_environment_resource_defaults", lambda: {"jobs": "2"})
    monkeypatch.setattr(cli, "_restart_with_locked_environment_defaults",
                        lambda args, defaults: 23 if args == [] else 1)
    assert cli.bootstrap_cli_main([]) == 23
    assert source.tell() == 0


def test_main_file_uses_the_launch_mode_and_the_live_module_namespace(tmp_path, monkeypatch):
    from tests.owned_ir_validation import verify_ir_text
    from tests.python.test_owned_import_binding_roots import body, emit

    text = emit(tmp_path, monkeypatch, "def probe():\n    return __file__\n\nprint(probe())\n")
    verify_ir_text(text)
    main = body(text, "main")
    assert main.index("@py_set_program_args(") < main.index("@py_program_mode(")
    dispatch = next(line for line in main.splitlines() if "switch i32 %program.mode" in line)
    assert "i32 3, label %main.file.done" in dispatch
    assert "i32 4, label %main.stdin" in dispatch
    publications = [line for line in main.splitlines()
                    if "@py_module_attr_set(" in line and "@.pyattr.__file__" in line]
    assert len(publications) == 2  # a real path or <stdin>, never the command scratch file
    probe = body(text, "user_consumer_probe")
    assert "@py_module_attr_get_site_indexed(" in probe
    assert "@.pcc.module.attr.site.consumer.__file__" in probe
    assert "exc.NameError" in probe


# What pcc does with the command lines of python3. Every case runs under
# CPython and then under pcc, in the same directory.
_INLINE_IDENTITY = """
import sys
print(__name__, __package__, sys.argv, repr(sys.path[0]))
print(globals().get("__file__"), getattr(sys.modules["__main__"], "__file__", None))
try:
    print(__file__, __file__ is globals()["__file__"])
except NameError as error:
    print(type(error).__name__, error.name)
"""


_COMMAND_LINE_FILES = {
    "start.py": """
import sys

print(__name__, repr(__package__), __spec__ and (__spec__.name, __spec__.parent, __spec__.origin == __file__))
print(sys.argv, sys.path[0] in ("", __file__.rpartition("/")[0]))
sys.exit(3 if "fail" in sys.argv else None)
""",
    "tool/__init__.py": "from .parts import scale\nLIMIT = scale(2)\n",
    "tool/parts/__init__.py": "from .. import __name__ as parent\nfrom .leaf import scale\n",
    "tool/parts/leaf.py": "def scale(value):\n    return value * 21\n",
    "tool/deep.py": "from ...outside import name\n",
    "tool/__main__.py": """
import sys

try:
    from . import LIMIT
    from .parts import parent, scale
    from .parts.leaf import scale as same
except ImportError as error:
    print(type(error).__name__, error)
else:
    print(LIMIT, parent, scale is same, scale.__module__)
print(__name__, repr(__package__), __spec__ and (__spec__.name, __spec__.parent), type(__loader__).__name__)
print(sorted(name for name in sys.modules if name.startswith("tool")), sys.argv[1:])
""",
    "nested/__main__.py": "print(repr(__package__), __spec__.name)\n",
    "outer/__init__.py": "print('outer runs', __name__)\n",
    "outer/inner/__init__.py": "print('inner runs', __name__)\n",
    "outer/inner/start.py": "import sys\nprint(__name__, __package__, 'outer.inner' in sys.modules)\n",
}


@pytest.fixture(params=[
    pytest.param("pcc0", id="pcc0"), pytest.param("pcc1", id="pcc1", marks=pytest.mark.integration),
])
def pcc_command(request):
    if request.param == "pcc1":
        return [str(request.getfixturevalue("native_pcc1_compiler"))], {}
    return [sys.executable, "-m", "pcc"], {"PYTHONPATH": str(Path(__file__).resolve().parents[2])}


@pytest.mark.parametrize("arguments, text", [
    (("start.py", "a", "-b"), None),
    (("start.py", "fail"), None),
    (("-m", "start", "a", "-b"), None),
    (("-m", "tool", "one"), None),
    (("tool/__main__.py", "one"), None),
    (("-m", "tool.deep"), None),
    (("-m", "nested"), None),
    (("-m", "outer.inner.start"), None),
    (("outer/inner/start.py",), None),
    (("-c", _INLINE_IDENTITY, "x", "-y"), None),
    (("-", "x"), _INLINE_IDENTITY),
    ((), _INLINE_IDENTITY + "sys.exit(7)\n"),
    (("-c", "   import sys; print(sys.argv)", "--help", "-o", "--"), None),
    (("-m", "start", "--help", "-o", "--"), None),
], ids=("script", "exit-status", "module", "package", "file-of-package", "beyond-package",
        "namespace-package", "parents-first", "file-of-inner-package", "command", "stdin",
        "implicit-stdin", "dedent-and-command-args", "module-args"))
def test_command_line_matches_cpython(arguments, text, tmp_path, pcc_command, pcc_runtime_archive):
    for name, source in _COMMAND_LINE_FILES.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source.lstrip(), encoding="utf-8")
    env = {name: value for name, value in os.environ.items() if name not in ("LC_ALL", "PYTHONPATH")}
    env["PYTHONDONTWRITEBYTECODE"] = "1"

    def run(command, **settings):
        done = subprocess.run([*command, *arguments], input=text or "", cwd=tmp_path, env=dict(env, **settings),
                              capture_output=True, text=True, timeout=400)
        # CPython's -m runs the module from runpy, which it has frozen.
        errors = [line for line in done.stderr.splitlines() if "<frozen runpy>" not in line]
        return done.returncode, done.stdout, errors

    expected = run([sys.executable])
    command, settings = pcc_command
    actual = run(command, **settings, PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive), PCC_HOST_PYTHON="/usr/bin/false",
                 PCC_HOST_PCC="/usr/bin/false", PCC_PY_RUN_CACHE_DIR=str(tmp_path / "run-cache"))
    assert actual == expected

"""The builtins ``exit`` and ``quit`` and the value ``sys.exit``.

CPython's site module puts two Quitter objects in builtins; pcc ports
the class as the owned ``_sitebuiltins`` module and binds an unshadowed
``exit`` or ``quit`` to the instances of ``_pcc_site``, as a value and as a direct call.
Calling one closes sys.stdin and raises SystemExit. ``sys.exit`` read as
a value (``f = sys.exit``, ``from sys import exit``) is one builtin
function of module sys, with CPython's argument errors. A local or a
module binding of the name still shadows the builtin.
"""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap

import pytest

PROGRAM = textwrap.dedent(
    """
    import sys
    import sys as system
    from sys import exit as sys_exit


    def show(f, *args, **kwargs):
        try:
            f(*args, **kwargs)
            print("returned")
        except SystemExit as e:
            print("SystemExit", repr(e.code), e.args)
        except TypeError as e:
            print("TypeError", e)


    def via_sys(code):
        f = sys.exit
        f(code)


    def via_exit(code):
        g = exit
        g(code)


    def via_quit():
        q = quit
        q()


    def local_exit():
        exit = lambda code: "local " + str(code)
        return exit(1)


    class Holder:
        exit = 7


    print(repr(exit), repr(quit))
    print(str(exit))
    print(type(exit).__name__, callable(exit), callable(sys.exit))
    show(via_sys, 3)
    show(via_sys, "msg")
    show(via_exit, 4)
    show(via_quit)
    show(exit, None)
    show(sys.exit)
    show(sys_exit, 1, 2)
    show(sys_exit, code=1)
    show(quit, 6)
    print(local_exit(), Holder.exit)
    fs = [sys.exit, exit, sys_exit]
    print(len(fs), fs[0] is sys.exit, fs[1] is exit, fs[2] is sys.exit)
    aliased = system.exit
    print(aliased is sys.exit, aliased is sys_exit)
    print(sys.exit.__name__, sys.exit.__module__)
    try:
        exit(8)
    except SystemExit as e:
        print("caught", e.code, sys.stdin.closed)
    exit(5)
    """
)

SHADOWED = textwrap.dedent(
    """
    print(repr(exit))


    def exit(code=None):
        return "mine", code


    print(exit(3))
    """
)


def test_import_scan_pulls_in_sitebuiltins_only_for_the_names():
    from pcc.frontends.python.pipeline_import_scan import _source_names_builtin

    names = ("exit", "quit")
    assert _source_names_builtin("exit(1)\n", names)
    assert _source_names_builtin("q = quit\n", names)
    assert not _source_names_builtin("import sys\nsys.exit(1)\n", names)
    assert not _source_names_builtin("on_exit = 1\nquitting = 2\n", names)
    assert not _source_names_builtin("exit = 1\nf(quit=2, exit = 3)\n  # quit\n", names)
    assert _source_names_builtin("exit == 1\n", names)


def test_import_scan_links_pydoc_for_a_call_of_help():
    from pcc.frontends.python.pipeline_import_scan import _iter_source_import_specs

    def linked(source):
        return "pydoc" in _iter_source_import_specs(source, top_level_only=False)

    for source in ("help(3)\n", "show = help\n", "import builtins\nbuiltins.help(3)\n",
                   "def f(help=None):\n    pass\nhelp(f)\n"):
        assert linked(source), source
    for source in ("exit()\n", "# help(3)\n", "print('help(3)')\n", "parser.add(help='x')\nself.help(3)\n",
                   "def option(help):\n    return add(help=help)\n", "def help(x): pass\nhelp(3)\n",
                   "from x import help\nhelp(3)\n", "def f(help: str):\n    g(help)\n"):
        assert not linked(source), source


def _run_both(tmp_path, name, program):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / (name + ".py")
    binary = tmp_path / (name + ".out")
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True,
        timeout=60, stdin=subprocess.DEVNULL,
    )
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=60,
        env=environment, stdin=subprocess.DEVNULL,
    )
    return expected, native


@pytest.mark.integration
def test_exit_quit_and_sys_exit_values_match_cpython_natively(tmp_path):
    expected, native = _run_both(tmp_path, "site_exit", PROGRAM)
    assert expected.returncode == 5, expected.stderr
    assert "Quitter True True" in expected.stdout
    assert "caught 8 True" in expected.stdout
    assert native.stderr == expected.stderr
    assert native.stdout == expected.stdout
    assert native.returncode == expected.returncode


@pytest.mark.integration
def test_module_binding_shadows_exit_once_bound(tmp_path):
    expected, native = _run_both(tmp_path, "site_exit_shadowed", SHADOWED)
    assert expected.returncode == 0, expected.stderr
    assert "('mine', 3)" in expected.stdout
    assert native.stderr == expected.stderr
    assert native.stdout == expected.stdout
    assert native.returncode == 0

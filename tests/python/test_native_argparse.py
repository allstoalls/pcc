"""argparse is CPython's, and prints what CPython prints.

Help and usage text, wrapped to COLUMNS; errors, with the usage on standard
error and exit status 2; subparsers with aliases, argument groups, mutually
exclusive groups, every nargs and action, custom actions and types, the four
formatter classes, @-files, parents and conflict handlers, and the command
line of a NumPy code generator. Each program runs under CPython and compiled
with pcc's self backend, with the color variables unset, and the two give the
same standard output, standard error and exit status.
"""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

_PROGRAMS = {
    'options_and_help': r'''
import argparse, sys, os
os.environ["COLUMNS"] = "80"
p = argparse.ArgumentParser(prog="demo", description="A demo program.", epilog="The end.")
p.add_argument("infile", type=str, help="Path to the input file")
p.add_argument("-o", "--outfile", type=str, help="Path to the output file (default: %(default)s)", default="a.out")
p.add_argument("-n", type=int, default=3, metavar="N")
p.add_argument("-v", "--verbose", action="count", default=0)
p.add_argument("--flag", action=argparse.BooleanOptionalAction)
p.add_argument("--mode", choices=["a", "b"])
g = p.add_mutually_exclusive_group()
g.add_argument("--x", action="store_true"); g.add_argument("--y", action="store_const", const=4)
p.add_argument("rest", nargs="*")
p.print_help()
for a in (["f"], ["f", "-o", "z", "-n", "5", "-vv", "--no-flag", "--mode", "b", "q", "r"], ["f", "--mode", "c"], ["--x", "--y", "f"], [], ["f", "-n", "x"], ["f", "--bogus"], ["f", "--out=k", "--x"], ["-h"]):
    try: print(p.parse_args(a))
    except SystemExit as e: print("exit", e.code)
''',
    'subparsers_groups_and_formatters': r'''
# argparse: subparsers, groups, types, nargs, errors, formatters
import argparse, sys, os, io
os.environ["COLUMNS"] = "78"
def show(p, *args, known=False):
    try:
        r = p.parse_known_args(list(args)) if known else p.parse_args(list(args))
        print(args, "->", r)
    except SystemExit as e: print(args, "exit", e.code)
    except Exception as e: print(args, type(e).__name__, e)
p = argparse.ArgumentParser(prog="tool", usage=None, description="Top level tool that does many things and has a long description which wraps around.")
p.add_argument("--version", action="version", version="%(prog)s 1.2")
p.add_argument("-q", "--quiet", action="store_false", dest="loud", help="be quiet")
sub = p.add_subparsers(dest="cmd", title="commands", description="valid commands", help="sub help", metavar="COMMAND")
a = sub.add_parser("add", help="add things", aliases=["plus"], description="Add.")
a.add_argument("nums", type=int, nargs="+", help="numbers")
a.add_argument("--scale", type=float, default=1.0, help="scale (default %(default)s, type %(type)s)")
b = sub.add_parser("sub", help="subtract", formatter_class=argparse.RawDescriptionHelpFormatter, description="Line one\n    line two\n", epilog="  kept\n   as is")
b.add_argument("a", type=lambda s: int(s, 0)); b.add_argument("b", nargs="?", default=7, type=int, choices=range(5, 10))
p.print_help(); a.print_help(); b.print_help(); p.print_usage()
show(p, "add", "1", "2"); show(p, "plus", "1", "--scale", "2.5"); show(p, "sub", "0x10"); show(p, "sub", "3", "4")
show(p, "sub", "3", "9"); show(p, "bogus"); show(p); show(p, "--version"); show(p, "-q", "add", "x"); show(p, "add")
p = argparse.ArgumentParser(prog="n", add_help=False, fromfile_prefix_chars="@", allow_abbrev=False, argument_default=argparse.SUPPRESS)
p.add_argument("-a", nargs=2, metavar=("X", "Y")); p.add_argument("-b", nargs="*"); p.add_argument("-c", nargs="?", const="C", default="D")
p.add_argument("-e", action="append"); p.add_argument("-f", action="append_const", const=1, dest="e"); p.add_argument("-x", action="extend", nargs="+")
p.add_argument("--long-name", type=int); p.add_argument("pos", nargs=argparse.REMAINDER)
print(p.format_usage(), end="")
show(p); show(p, "-a", "1", "2", "-b", "-c", "-e", "q", "-f", "-x", "1", "2", "-x", "3"); show(p, "-a", "1"); show(p, "-b", "1", "2", "--", "-z", "y")
show(p, "--long", "4"); show(p, "--long-name=5", "r1", "-a", "r2"); show(p, "-cQ", "-e=1"); show(p, "--nope", known=True)
with open("ag2.args", "w") as fh: fh.write("-e\nfromfile\n--long-name=12\n")
show(p, "@ag2.args"); show(p, "@missing.args"); os.remove("ag2.args")
p = argparse.ArgumentParser(prog="g", formatter_class=argparse.ArgumentDefaultsHelpFormatter)
g = p.add_argument_group("paths", "where files are"); g.add_argument("--root", default="/usr", help="root dir"); g.add_argument("--none", help="nothing")
m = p.add_mutually_exclusive_group(required=True); m.add_argument("--one", action="store_true"); m.add_argument("--two", action="store_const", const="2", help="two")
p.add_argument("--hidden", help=argparse.SUPPRESS); p.add_argument("--pct", help="100%% sure"); p.add_argument("--req", required=True, type=int)
p.print_help(); show(p, "--one", "--req", "1"); show(p, "--req", "1"); show(p, "--one", "--two", "--req", "1"); show(p, "--one")
def positive(s):
    v = int(s)
    if v <= 0: raise argparse.ArgumentTypeError(f"{s} is not positive")
    return v
class Up(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None): setattr(namespace, self.dest, (values.upper(), option_string))
p = argparse.ArgumentParser(prog="t", exit_on_error=False, formatter_class=argparse.MetavarTypeHelpFormatter)
p.add_argument("-p", type=positive, default=1); p.add_argument("-u", action=Up, type=str); p.add_argument("--in", type=argparse.FileType("r"), dest="inp")
show(p, "-p", "3", "-u", "abc"); show(p, "-p", "0"); show(p, "-p", "z"); show(p, "--in", "/does/not/exist")
p.set_defaults(extra=[1]); ns = argparse.Namespace(p=9, z=1); print(p.parse_args(["-u", "k"], ns), ns is not None, "z" in ns, "y" in ns, ns == argparse.Namespace(**vars(ns)), p.get_default("extra"), vars(ns))
p = argparse.ArgumentParser(prog="i"); p.add_argument("--foo"); p.add_argument("cmd"); p.add_argument("rest", nargs="*", type=int)
try: print(p.parse_intermixed_args("doit 1 --foo bar 2 3".split()))
except Exception as e: print(type(e).__name__, e)
try: p.add_argument("--foo")
except Exception as e: print(type(e).__name__, e)
try: p.add_argument("bad", "--worse")
except Exception as e: print(type(e).__name__, e)
try: p.add_argument("--n", nargs=0)
except Exception as e: print(type(e).__name__, e)
par = argparse.ArgumentParser(add_help=False); par.add_argument("--parent", type=int)
c = argparse.ArgumentParser(prog="child", parents=[par], conflict_handler="resolve", prefix_chars="-+"); c.add_argument("+x", "++xx", action="store_true"); c.add_argument("-h", help="mine")
c.print_help(); show(c, "--parent", "2", "+x", "-h", "1"); print(repr(c)); print(c._actions[0])
''',
    'command_line': r'''
import argparse, sys
# As NumPy's code generators read their command line.
parser = argparse.ArgumentParser(prog="gen")
parser.add_argument("-o", "--outfile", type=str, help="Path to the output file")
parser.add_argument("--ignore", type=str, default=None)
parser.add_argument("sources", nargs="+")
args = parser.parse_args()
print(args.outfile, args.ignore, args.sources)
parser.parse_args(sys.argv[1:] + ["--bogus"])
''',
}

_ARGUMENTS = {"command_line": ["-o", "out.c", "a.txt", "b.txt"]}


def _environment():
    environment = {
        k: v for k, v in os.environ.items()
        if k not in ("PYTHON_COLORS", "NO_COLOR", "FORCE_COLOR", "COLUMNS", "LINES")
    }
    environment["TERM"] = "dumb"
    return environment


@pytest.mark.parametrize("name", sorted(_PROGRAMS))
def test_argparse_matches_cpython(tmp_path, name):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / (name + ".py")
    binary = tmp_path / (name + ".out")
    source.write_text(_PROGRAMS[name], encoding="utf-8")
    arguments = _ARGUMENTS.get(name, [])
    expected = subprocess.run(
        [sys.executable, "-I", str(source), *arguments], capture_output=True,
        text=True, timeout=120, cwd=tmp_path, env=_environment(),
    )
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary), *arguments], capture_output=True, text=True, timeout=120,
        cwd=tmp_path, env={**_environment(), "PATH": "/nonexistent"},
    )
    assert native.stdout == expected.stdout
    assert native.stderr.replace(name + ".out", name + ".py") == expected.stderr
    assert native.returncode == expected.returncode

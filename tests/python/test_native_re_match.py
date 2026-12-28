"""``re``'s functions and patterns are ordinary module members and objects.

They can be imported under another name, bound as methods, stored in modules,
classes and locals, and passed on. The programs print the same in CPython and
compiled with pcc's self backend, without libpython.
"""

from __future__ import annotations

import os
import subprocess
import sys

_NAMES = r'''
import re
import re as regex
from re import match, search, compile as compile_pattern, findall, sub as replace

has_word = re.compile("b+", re.I).search
at_start = compile_pattern("a+", regex.I | regex.M).match
words = re.compile(r"\b[a-z][\w$]*\b", re.I).findall
word = re.compile(r"b+", re.I)

class Parser:
    sep = re.compile(r"\s|,|([+-])")
    pat = re.compile(r"^x+")
    def split(self, text: str):
        return re.split(self.sep, text), self.sep.split(text, 1)
    def starts(self, text: str) -> bool:
        return self.pat.match(text) is not None

def module_functions() -> None:
    print(re.match("a+", "aa"), match("\\d+", "123"), re.match("abc", "ABC", re.I))
    print(search("b+", "aaBBBcc", re.I), re.search("^b+", "aaBBBcc", re.I), re.match("z+", "aa"))
    print(findall(r"\(.*?\)", "a(x)b(y)"), replace("a", "b", "aba"), regex.fullmatch("a|ab", "ab"))
    print(re.split("/", "alpha/beta/gamma", maxsplit=1), re.split("/", "alpha/beta/gamma", maxsplit=0))

def bound_methods() -> None:
    print(has_word("xxBBB"), at_start("AAAxxx"), words("a + beta_2 + 3"))
    print(re.compile(r"[ \t\n\r]*").match("x", 1).end(), re.compile("b").search("ab", 1).start())
    print(word.match("BBB"), word.search("xxBBB"), word)

def local_pattern(text: str) -> bool:
    prune = re.compile(r"(?:[~#]|\.py[co]|\.o)$")
    return prune.search(text) is not None

def returned():
    pattern = re.compile(r"b+")
    return pattern

module_functions()
bound_methods()
print(local_pattern("a.pyc"), local_pattern("a.py"), returned().findall("abbab"))
print(Parser().split("a b,c+d"), Parser().starts("xxa"), Parser().starts("a"))
print({"w": word}["w"].search("ab").span(), [p.pattern for p in (word, returned(), Parser.pat)])
'''


def _native_output(tmp_path, name, program):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / (name + ".py")
    binary = tmp_path / (name + ".out")
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=120,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120,
        env={**os.environ, "PATH": "/nonexistent"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    return expected.stdout.splitlines(), native.stdout.splitlines()


def test_re_members_bind_as_ordinary_objects(tmp_path):
    expected, native = _native_output(tmp_path, "re_members", _NAMES)
    assert native == expected


_GROUPS = r'''
import re

class Name(str):
    pass

class NumericName(str):
    def __index__(self):
        print("index")
        return 2

class Position:
    def __index__(self):
        return 1

match = re.fullmatch(r"(?P<first>a)(?P<second>bc)(?P<absent>d)?", "abc")
print(match.group("first", "second", "absent"), match.span("absent"))
print(match.start("second"), match.end("second"), match["first"])
print(match.group(Name("first")), match.group(Position()))
key = NumericName("first")
print(match.group(key), match[key], match.span(key))
for invalid in ("missing", -1, 4):
    try:
        match.group(invalid)
    except IndexError as error:
        print(str(error))
    else:
        raise AssertionError("invalid group accepted")
'''


def test_group_names_and_numeric_overrides(tmp_path):
    expected, native = _native_output(tmp_path, "re_groups", _GROUPS)
    assert native == expected

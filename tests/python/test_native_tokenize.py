"""tokenize and token are CPython's, and produce CPython's tokens.

generate_tokens and tokenize give the same TokenInfo tuples, exact types and
errors for code with f-strings, continuation lines, non-ASCII names and bad
indentation; detect_encoding reads coding cookies and the UTF-8 signature;
untokenize round-trips; tokenize.open and the command line print what
CPython's do. NumPy's Tempita reads its function signatures with
generate_tokens. Each program prints the same in CPython and compiled with
pcc's self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

_PROGRAMS = {
    'token_streams': r"""
import io, tokenize, token
def show(text):
    try:
        for t in tokenize.generate_tokens(io.StringIO(text).readline): print(t, t.exact_type)
    except (tokenize.TokenError, SyntaxError) as e: print(type(e).__name__, e.args)
show("def f(a, *b):\n    'doc'\n    return a + 0x1F  # c\n\nx = f'{a!r:>{w}}b' ** 2\n")
show("é = '''a\nb''' + f(1,\n  2)\n")
show("(a\n"); show("'abc\n"); show("if 1:\n  a\n b\n")
print(token.tok_name[token.NAME], token.N_TOKENS, tokenize.ISTERMINAL(3), len(token.EXACT_TOKEN_TYPES))
""",
    'encodings_untokenize_and_main': r'''
import io, os, sys, tempfile, tokenize
def t(f, *a):
    try: print(repr(f(*a)))
    except Exception as e: print(type(e).__name__, e.args)
def det(*lines): return tokenize.detect_encoding(iter(lines).__next__)
t(det, b"a\n"); t(det, b"# -*- coding: latin-1 -*-\n"); t(det, b"#!x\n", b"# vim: set fileencoding=UTF-8 :\n"); t(det, b"\xef\xbb\xbfa\n"); t(det, b"\xef\xbb\xbf# coding: latin-1\n")
t(det, b"# coding: nope\n"); t(det, b"a\xff\n"); t(det, b""); t(det); t(det, b"\n", b"# coding: ascii\n"); t(det, b"a\n", b"# coding: ascii\n"); t(det, b"\xef\xbb\xbf# coding: utf8\n"); t(det, b"a\0b\n")
src = b"# coding: latin-1\nx = '\xe9'  # \xe8\nif x:\n\ty = f'{x!r}{{'\n\n\n  # c\nz\n"
toks = list(tokenize.tokenize(io.BytesIO(src).readline)); print(len(toks), toks[0], toks[4])
t(tokenize.untokenize, toks); t(tokenize.untokenize, [x[:2] for x in toks])
s = "def f(a, b = 1):\n    return  (a+\n  b)   \\\n  - 1\n"
g = list(tokenize.generate_tokens(io.StringIO(s).readline)); print(tokenize.untokenize(g) == s, repr(tokenize.untokenize(t[:2] for t in g)))
t(list, tokenize.generate_tokens(io.StringIO("a = (").readline)); t(list, tokenize.generate_tokens(io.StringIO('"""a').readline)); t(list, tokenize.generate_tokens(io.StringIO('if 1:\n  a\n b').readline)); t(list, tokenize.generate_tokens(io.StringIO('0x').readline))
d = tempfile.mkdtemp(); p = os.path.join(d, "a.py"); open(p, "wb").write(src)
with tokenize.open(p) as f: print(repr(f.read()), f.encoding, f.mode)
sys.stdout.flush()
tokenize._main([p]); tokenize._main(["-e", p])
open(p, "wb").write(b"a = (\n"); sys.stdout.flush()
try: tokenize._main([p])
except SystemExit as e: print("exit", e.code)
print([c.__name__ for c in tokenize.TokenInfo.__mro__], tokenize.TokenInfo._fields, sorted(tokenize.__all__)[:5], tokenize.OP)
os.remove(p); os.rmdir(d)
''',
    'token_info_subclass': r'''
import collections
class TokenInfo(collections.namedtuple('TokenInfo', 'type string start end line')):
    def __repr__(self): return "TI(" + str(self.type) + ")" + self._replace(type="x").type
    @property
    def exact_type(self): return self.type + 1
t = TokenInfo._make((1, "a", (1, 2), (3, 4), "l"))
print(t, t.exact_type, t[1], len(t), isinstance(t, tuple), type(t).__name__)
a, b, (c, d), (e, f), g = t
print(a, b, c, d, e, f, g, t == (1, "a", (1, 2), (3, 4), "l"), t._fields)
''',
}


def _outputs(tmp_path, name, program):
    """CPython's and the self-backend program's standard output."""
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / (name + ".py")
    binary = tmp_path / (name + ".out")
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", "-W", "ignore", str(source)],
        capture_output=True, text=True, timeout=120, cwd=tmp_path,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120, cwd=tmp_path,
        env={**os.environ, "PATH": "/nonexistent"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    return expected.stdout.splitlines(), native.stdout.splitlines()


@pytest.mark.parametrize("name", sorted(_PROGRAMS))
def test_tokenize_matches_cpython(tmp_path, name):
    expected, native = _outputs(tmp_path, name, _PROGRAMS[name])
    assert native == expected

"""A str operation that changes nothing gives the str itself, as in CPython.

A program compares by ``is`` what each operation gives with the str that it
had, and prints what replace, partition, concatenation and the others give for
texts put together by chance. What an instance of a str subclass gives is a new
str each time. CPython running the same program is the judge.
"""

from __future__ import annotations

import contextlib
import io
import random
import subprocess

import pytest

from pcc.frontends.python.pipeline import compile_python

SAME = '''
text = "".join(["na", "me = ", "value"])
wide = "".join(["日", "本"])
empty = "".join([])


def report(label, got, source):
    print(label, got is source, repr(got))


for s in (text, wide):
    n = len(s)
    report("s[:]", s[:], s)
    report("s[0:n]", s[0:n], s)
    report("s[0:]", s[0:], s)
    report("s[:n+9]", s[: n + 9], s)
    report("s+''", s + "", s)
    report("''+s", "" + s, s)
    report("s+empty", s + empty, s)
    report("s.strip()", s.strip(), s)
    report("s.rstrip(nl)", s.rstrip("\\n"), s)
    report("s.lstrip()", s.lstrip(), s)
    report("replace", s.replace("zz", "y"), s)
    report("replace0", s.replace("a", "y", 0), s)
    report("ljust", s.ljust(2), s)
    report("rjust", s.rjust(2), s)
    report("center", s.center(1), s)
    report("zfill", s.zfill(1), s)
    report("removeprefix", s.removeprefix("zz"), s)
    report("removesuffix", s.removesuffix("zz"), s)
    report("split", s.split("\\n")[0], s)
    report("splitmax0", s.split("\\n", 0)[0], s)
    report("rsplit", s.rsplit("\\n")[0], s)
    report("splitlines", s.splitlines()[0], s)
    report("partition", s.partition("\\n")[0], s)
    report("rpartition", s.rpartition("\\n")[2], s)
    report("join", "x".join([s]), s)
    report("str", str(s), s)
    report("fstring", f"{s}", s)
    report("format", format(s, ""), s)
    report("percent", "%s" % s, s)
    report("percent1", "%s" % (s,), s)
    report("times", s * 1, s)
    report("rtimes", 1 * s, s)
    report("getitem", s[0], s[0])
    report("slice1", s[0:1], s[0])
    report("last", s[n - 1 :], s[-1])
    sep = "".join([" ", "= "])[:2]
    report("sep", s.partition(sep)[1], sep)
    report("cased", s.casefold(), s)
    report("expand", s.expandtabs(), s)
    report("translate", s.translate({}), s)
line = "".join(["br", "\\n"])
newline, letter, none = line[2], "ab"[0], line[5:]
report("nl", line[2:], newline)
report("nl2", line[len("br") :], newline)
report("nl3", line.partition("\\n")[1], line.partition("\\n")[1])
report("nl4", line.removeprefix("br"), newline)
report("nl5", line.replace("br", ""), line.replace("br", ""))
report("nl6", line.lstrip("br"), newline)
report("nl7", none + line[2:], newline)
report("nl8", "a\\nb".split("\\n")[0], letter)
report("nl9", " a ".split()[0], letter)
report("chr", chr(97), letter)
report("iter", [c for c in "ab"][0], letter)
report("empty2", line.strip("br\\n"), none)
report("empty3", "".join([]), none)
report("empty5", "a,".split(",")[1], none)
report("empty6", str(), none)
report("empty7", "a".partition(",")[2], none)
report("bytes", b"a".decode(), letter)
report("bytes0", b"".decode(), none)
report("times0", "ab" * 0, none)
'''


SUBCLASS = '''
class Name(str):
    pass


changes_nothing = [
    ("strip", lambda s: s.strip()),
    ("lstrip", lambda s: s.lstrip()),
    ("rstrip", lambda s: s.rstrip()),
    ("strip x", lambda s: s.strip("x")),
    ("lstrip x", lambda s: s.lstrip("x")),
    ("rstrip x", lambda s: s.rstrip("x")),
    ("[:]", lambda s: s[:]),
    ("[0:99]", lambda s: s[0:99]),
    ("[::1]", lambda s: s[::1]),
    ("+ ''", lambda s: s + ""),
    ("'' +", lambda s: "" + s),
    ("* 1", lambda s: s * 1),
    ("1 *", lambda s: 1 * s),
    ("* True", lambda s: s * True),
    ("__mul__", lambda s: s.__mul__(1)),
    ("__getnewargs__", lambda s: s.__getnewargs__()[0]),
    ("replace", lambda s: s.replace("x", "y")),
    ("replace 0", lambda s: s.replace("a", "y", 0)),
    ("replace same", lambda s: s.replace("a", "a")),
    ("expandtabs", lambda s: s.expandtabs()),
    ("splitlines", lambda s: s.splitlines()[0]),
    ("split", lambda s: s.split()[0]),
    ("join", lambda s: "".join([s])),
    ("join t", lambda s: "".join((s,))),
    ("removeprefix", lambda s: s.removeprefix("x")),
    ("removesuffix", lambda s: s.removesuffix("x")),
    ("ljust", lambda s: s.ljust(1)),
    ("rjust", lambda s: s.rjust(1)),
    ("center", lambda s: s.center(1)),
    ("zfill", lambda s: s.zfill(1)),
    ("translate", lambda s: s.translate({})),
    ("str", lambda s: str(s)),
    ("format", lambda s: format(s)),
    ("fstring", lambda s: f"{s}"),
    ("%", lambda s: "%s" % s),
    ("{}", lambda s: "{}".format(s)),
    ("__str__", lambda s: s.__str__()),
    ("__format__", lambda s: s.__format__("")),
    ("lower", lambda s: s.lower()),
    ("str.strip", lambda s: str.strip(s)),
    ("getattr", lambda s: getattr(s, "strip")()),
]
for text in ("".join(["ab", "cd"]), "".join(["a", "汉"])):
    name = Name(text)
    for label, operation in changes_nothing:
        got, again = operation(name), operation(name)
        print(label, type(got) is str, got == text, got is again, got is text, got is name)
    print(name, len(name), name.strip("d"), Name(name) == name, type(Name(name)) is Name)
'''


def cases():
    chance = random.Random(11)
    for _ in range(700):
        letters = chance.choice(["ab", "a本b", "abcd"])
        yield (
            "".join(chance.choice(letters) for _ in range(chance.randrange(14))),
            "".join(chance.choice(letters) for _ in range(chance.randrange(4))),
            "".join(chance.choice("xyé") for _ in range(chance.randrange(4))),
            chance.randrange(-1, 5),
        )


VALUES = f'''
CASES = {list(cases())!r}
for text, old, new, limit in CASES:
    cut = (text.partition(old), text.rpartition(old)) if old else ()
    print(repr(text.replace(old, new, limit)), len(text.replace(old, new)), cut, repr(text + old), len(text + old))
    print(text.strip(old), text.splitlines(), (text + "\\n").splitlines(True), text.expandtabs(3), text[1:], old.join([text]), old.join((text,)), old.join([text, new]))
'''


@pytest.mark.parametrize("program", [SAME, SUBCLASS, VALUES], ids=["same", "subclass", "values"])
def test_a_program_gets_what_cpython_gives(tmp_path, pcc_runtime_archive, program):
    source, binary = tmp_path / "unchanged.py", tmp_path / "unchanged"
    source.write_text(program, encoding="utf-8")
    expected = io.StringIO()
    with contextlib.redirect_stdout(expected):
        exec(compile(program, str(source), "exec"), {"__name__": "__main__"})  # noqa: S102
    compile_python(str(source), str(binary), runtime_archive=pcc_runtime_archive)
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stderr
    assert ran.stdout.splitlines() == expected.getvalue().splitlines()

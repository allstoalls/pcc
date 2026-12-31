"""raise UserExceptionSubclass(args) preserves __init__ attributes, str() and
args under strict no-libpython.

`raise MyError(404, "not found")` for a custom exception with __init__ used to
skip __init__ entirely (the raise path called py_exc_new_with_class(cls,
args[0]-as-message)), so `e.code` -> AttributeError and str(e) was the code, not
the message. Fix: the raise path constructs the instance as a call of the class
does (runs __init__); py_raise_normalize keeps the instance as-is; exc_to_class
projects instances to their class for except-matching; super().__init__(*args)
stores `args` (so str(e)/e.args work); py_obj_str gives the BaseException
message for an exc-subclass instance; and a no-__init__ subclass stores its
constructor args too.

Runs under ``--backend self`` in DEFAULT runtime mode.
"""
from __future__ import annotations
import os, subprocess, sys
from pathlib import Path


def _run(tmp_path, source):
    src = tmp_path / "p.py"; src.write_text(source, encoding="utf-8")
    exe = tmp_path / "p_bin"; env = os.environ.copy(); env.pop("LC_ALL", None)
    b = subprocess.run(["uv","run","pcc","--backend","self","--ir-scaffold=on",str(src),"-o",str(exe)], text=True, capture_output=True, timeout=420, env=env)
    assert b.returncode == 0, b.stderr
    r = subprocess.run([str(exe)], text=True, capture_output=True, timeout=30, env=env)
    assert r.returncode == 0, r.stderr
    return r.stdout


def test_user_exception_attrs_and_str(tmp_path):
    out = _run(tmp_path,
        "class MyError(Exception):\n"
        "    def __init__(self, code, msg):\n"
        "        super().__init__(msg)\n"
        "        self.code = code\n"
        "class PlainErr(Exception):\n"
        "    pass\n"
        "def main():\n"
        "    try:\n"
        "        raise MyError(404, 'not found')\n"
        "    except MyError as e:\n"
        "        print(e.code, str(e))\n"            # 404 not found
        "    try:\n"
        "        raise MyError(500, 'boom')\n"
        "    except Exception as e:\n"               # base-class catch
        "        print('base', e.code, str(e))\n"    # base 500 boom
        "    e2 = MyError(1, 'direct')\n"
        "    print(e2.code, str(e2), e2.args)\n"     # 1 direct ('direct',)
        "    try:\n"
        "        raise PlainErr('plain msg')\n"       # no-__init__ subclass
        "    except PlainErr as e:\n"
        "        print(str(e), e.args)\n"            # plain msg ('plain msg',)
        "main()\n")
    assert out.split("\n")[:4] == [
        "404 not found",
        "base 500 boom",
        "1 direct ('direct',)",
        "plain msg ('plain msg',)",
    ], out


RAISED_CLASSES = """class Made(Exception):
    def __init__(self):
        super().__init__("made")
        self.x = 1
class Below(Made):
    pass
class Other:
    def __init__(self):
        print("constructed")
try:
    raise Made
except Made as error:
    print(error.x, error.args)
def raise_below():
    raise Below
try:
    raise_below()
except Made as error:
    print(type(error).__name__, error.x, error.args)
try:
    raise Made from Below
except Made as error:
    print(error.x, type(error.__cause__).__name__, error.__cause__.x)
try:
    raise Other
except TypeError as error:
    print(error)
try:
    raise Other()
except TypeError as error:
    print(error)
"""


def test_raising_a_class_calls_it(tmp_path):
    """https://docs.python.org/3.15/reference/simple_stmts.html#the-raise-statement"""
    expected = subprocess.run([sys.executable, "-c", RAISED_CLASSES], text=True, capture_output=True, check=True, timeout=30)
    assert expected.stdout.splitlines()[:3] == ["1 ('made',)", "Below 1 ('made',)", "1 Below 1"]
    assert _run(tmp_path, RAISED_CLASSES) == expected.stdout


def test_unhandled_user_exception_prints_exception_heading(tmp_path):
    src = tmp_path / "p.py"
    src.write_text(
        "class MyError(Exception):\n"
        "    pass\n"
        "def main():\n"
        "    raise MyError('visible boom')\n"
        "main()\n",
        encoding="utf-8",
    )
    exe = tmp_path / "p_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    build = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(src),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=420,
        env=env,
    )
    assert build.returncode == 0, build.stderr
    run = subprocess.run(
        [str(exe)],
        text=True,
        capture_output=True,
        timeout=30,
        env=env,
    )
    assert run.returncode == 1
    assert "Unhandled non-exception object" not in run.stderr
    assert "MyError: visible boom" in run.stderr

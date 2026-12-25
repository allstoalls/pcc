"""Code objects of run-time source in pcc's ``marshal``, on the host.

They are pcc's own instructions, so a cache file of an import is only good for
the version that wrote it; the magic number tells the versions apart.
"""
from __future__ import annotations

import hashlib
import importlib.util
import re
import sys
import warnings
from pathlib import Path

import pytest

from tests.python import host_evaluator

STDLIB = host_evaluator.STDLIB
compiler = sys.modules["_pcc_compile"]
marshal = host_evaluator.load("marshal")

# The magic number and the sum of what a file with it depends on.
MAGIC = 50003
FORMAT = "75b51b67a1fcb31c"


def _code(source, name="<s>", mode="exec"):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return host_evaluator.run_compile((source, name, mode), {"dont_inherit": True}, 0)


def _fields(code):
    """All fields of a code object and of those inside it."""
    left = {name: value for name, value in vars(code).items()
            if name not in ("_consts", "_watch", "_version", "_definition")}
    return left, [_fields(value) if type(value) is type(code) else (type(value), value) for value in code._consts]


@pytest.mark.parametrize("name", ["argparse.py", "ast.py", "typing.py", "inspect.py", "_pydecimal.py", "asyncio/tasks.py"])
def test_a_file_is_the_same_after_loading(name):
    code = _code((STDLIB / name).read_bytes(), name)
    again = marshal.loads(marshal.dumps(code))
    assert again == code
    assert _fields(again) == _fields(code)


def test_constants_places_and_file_names():
    code = _code("def f(): return 1.5, -0.0, 1e400, 2j, b'a', ..., 'a' in {'a', 'b'}, 10 ** 30\n\n\n"
                 "x = [f(a,\n   b) for a in b]\n")
    inside, = [value for value in code._consts if type(value) is type(code) and value._name == "f"]
    moved = code.replace(co_filename="other", co_firstlineno=11)
    code._consts[code._consts.index(inside)] = inside.replace(co_filename="third")
    for one in (code, moved):
        again = marshal.loads(marshal.dumps(one))
        assert _fields(again) == _fields(one)
        assert list(again.co_positions()) == list(one.co_positions())
    assert [value._filename for value in again._consts if type(value) is type(code)] == [
        value._filename for value in moved._consts if type(value) is type(code)]


def test_refusals():
    code = _code("a = 1")
    data = marshal.dumps(code)
    for call, message in ((lambda: marshal.dumps([code], allow_code=False), "marshalling code objects is disallowed"),
                          (lambda: marshal.loads(data, allow_code=False), "unmarshalling code objects is disallowed"),
                          (lambda: marshal.loads(data[:5] + b"i\0\0\0\0"), "bad marshal data (code object)")):
        with pytest.raises(ValueError, match=re.escape(message)):
            call()
    with pytest.raises(NotImplementedError):
        marshal.loads(__import__("marshal").dumps(compile("a = 1", "s", "exec")))
    for size in range(len(data)):
        with pytest.raises((EOFError, ValueError, TypeError)):
            marshal.loads(data[:size])


def test_the_magic_number_changes_with_the_format():
    """When this fails, add one to ``pyc_magic_number_token`` in ``_imp.py``
    and MAGIC, and take the sum that the failure shows. An instruction that
    does something else under its old number needs that too."""
    token, = re.findall(r"^pyc_magic_number_token = (\d+) \| 0x0A0D << 16$",
                        (STDLIB / "_imp.py").read_text(encoding="utf-8"), re.MULTILINE)
    numbers = sorted((value, name) for name, value in vars(compiler).items()
                     if name.isupper() and not name.startswith("_") and type(value) is int)
    assert len(numbers) > 80
    text = repr((numbers, compiler._STORED, marshal.version))
    found = int(token), hashlib.sha256(text.encode()).hexdigest()[:16]
    assert found == (MAGIC, FORMAT)
    assert int(token) != int.from_bytes(importlib.util.MAGIC_NUMBER[:2], "little")


def test_the_cache_tag_is_the_same_as_a_module_member_and_as_a_projection():
    # ``sys.implementation.cache_tag`` is a constant in compiled code.
    from pcc.driver.python_target import PYTHON_TARGET_MAJOR, PYTHON_TARGET_MINOR
    tag = f"pcc-{PYTHON_TARGET_MAJOR}{PYTHON_TARGET_MINOR}"
    assert f'cache_tag="{tag}"' in (STDLIB / "sys.py").read_text()
    lowering = STDLIB.parent / "frontends/python/codegen/attr_load_lowering.py"
    assert '("str", "pcc-" + str(PYTHON_TARGET_MAJOR) + str(PYTHON_TARGET_MINOR))' in lowering.read_text()

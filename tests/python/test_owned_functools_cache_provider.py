"""Exercise the callable cache provider, without decorator-call shortcuts."""

import os
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python


SOURCE = '''from functools import lru_cache
calls = 0
def counted(*args, **kwargs):
    global calls
    calls += 1
    return calls
def main():
    global calls
    for limit in [0, 1, 2, None]:
        calls = 0
        decorate = lru_cache(maxsize=limit)
        cached = decorate(counted)
        print(cached(1), cached(2), cached(1), cached(3), cached(2))
        print(tuple(cached.cache_info()))
        print(cached.cache_parameters())
        cached.cache_clear()
        print(tuple(cached.cache_info()))
    for typed in [False, True]:
        calls = 0
        cached = lru_cache(maxsize=4, typed=typed)(counted)
        print(cached(1), cached(1.0), cached(True))
    calls = 0
    cached = lru_cache(maxsize=4)(counted)
    print(cached(a=1, b=2), cached(b=2, a=1), cached(a=1, b=2))
    try:
        cached([])
    except TypeError:
        print("unhashable")
    uncached = lru_cache(maxsize=0)(counted)
    print(uncached([]))
main()
'''

# Packages that build a cache of their own import these two.
PARTS = '''import functools
from functools import _CacheInfo, _make_key

print(_make_key((1,), {}, False), _make_key(("x",), {}, False), _make_key(((1,),), {}, False))
print(_make_key((1,), {}, True), _make_key((1, 2.0), {}, True))
with_names = _make_key((1,), {"b": 2, "a": 3}, True)
print(with_names[:1], with_names[2:], with_names == _make_key((1,), {"b": 2, "a": 3}, True))
print(with_names == _make_key((1,), {"a": 3, "b": 2}, True), len({with_names, _make_key((1,), {"b": 2, "a": 3}, True)}))
print(_CacheInfo(1, 2, 3, 4), _CacheInfo._fields, _CacheInfo.__module__)


@functools.lru_cache(maxsize=2)
def doubled(value):
    return value * 2


print(doubled(2), doubled(2), doubled.cache_info(), type(doubled.cache_info()) is _CacheInfo)
try:
    functools.missing
except AttributeError as error:
    print(error)
'''


@pytest.mark.parametrize("program", [SOURCE, PARTS], ids=["caches", "parts"])
def test_owned_cache_provider_matches_cpython(tmp_path, pcc_runtime_archive, program):
    source = tmp_path / "cache_values.py"
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True,
                              text=True, timeout=10)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "cache_values"
    compile_python(
        str(source), str(binary), backend="self",
        runtime_archive=str(pcc_runtime_archive),
    )
    result = subprocess.run([str(binary)], capture_output=True, text=True,
                            timeout=20, env=dict(os.environ))
    assert result.returncode == 0, f"{result.stderr}"
    assert result.stdout == expected.stdout, f"{result.stdout}"

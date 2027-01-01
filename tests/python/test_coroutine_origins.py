"""Where a coroutine was created, for ``cr_origin`` and the warning of one never awaited.

https://docs.python.org/3/library/sys.html#sys.set_coroutine_origin_tracking_depth
"""
from tests.python.program_comparison import assert_same_as_cpython


PROGRAM = '''
import asyncio
import gc
import sys
import warnings


async def work():
    return 1


async def numbers():
    yield 1


def make():
    return work()


def shown(origin):
    return origin and [(line, name) for _, line, name in origin]


def close(coroutine):
    origin = coroutine.cr_origin
    coroutine.close()
    return shown(origin)


print(sys.get_coroutine_origin_tracking_depth(), close(make()))
for depth in (1, 2, 9):
    sys.set_coroutine_origin_tracking_depth(depth)
    print(sys.get_coroutine_origin_tracking_depth(), close(make()))
try:
    sys.set_coroutine_origin_tracking_depth(-1)
except ValueError as error:
    print(error)

sys.set_coroutine_origin_tracking_depth(3)
with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    make()
    gc.collect()
for one in caught:
    print(one.category.__name__, [line.strip() for line in str(one.message).splitlines() if "File" not in line])
sys.set_coroutine_origin_tracking_depth(0)


async def main():
    inner = make()
    try:
        return sys.get_coroutine_origin_tracking_depth(), shown(inner.cr_origin)[:1]
    finally:
        await inner


print(asyncio.run(main(), debug=True), sys.get_coroutine_origin_tracking_depth())
'''


def test_origins_and_the_warning(tmp_path, pcc_runtime_archive, python_program_compiler):
    assert_same_as_cpython(tmp_path, {"main.py": PROGRAM}, python_program_compiler, pcc_runtime_archive)

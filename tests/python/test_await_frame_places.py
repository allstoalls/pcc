"""The places of finished awaits in the frame of a coroutine are used again.

Each `await` keeps its awaitable and the operands around it in places of the coroutine's frame. When every await had
places of its own, each later suspension saved all of them, and the code of a function grew with the square of its awaits.
"""

import re

import pytest

from tests.python.program_comparison import assert_same_as_cpython


def _code(tmp_path, count):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / ("awaits_%d.py" % count)
    lines = ["import asyncio", "async def one(x):", "    return x", "async def many(seed):", "    total = [seed]"]
    for number in range(count):
        lines.append("    total.append(await one([total, %d]))" % number)
    lines += ["    return len(total)", "print(asyncio.run(many(1)))"]
    source.write_text("\n".join(lines) + "\n")
    output = tmp_path / ("awaits_%d.ll" % count)
    compile_python(str(source), str(output), backend="self", ir_scaffold_mode="on", emit_llvm_only=True)
    body = re.search(r"define[^\n]*many__gen_resume[^\n]*\{\n(.*?)\n\}", output.read_text(), re.S)
    assert body is not None
    return body.group(1).count("@py_gen_frame_move(")


def test_moves_grow_with_the_number_of_awaits(tmp_path):
    few, more, most = (_code(tmp_path, count) for count in (6, 12, 24))
    assert few > 0
    # Every await adds the same number of moves.
    assert most - more == 2 * (more - few)


_PROGRAM = """
import asyncio

log = []


class Resource:
    def __init__(self, name):
        self.name = name

    async def __aenter__(self):
        log.append("enter " + self.name)
        await asyncio.sleep(0)
        return self

    async def __aexit__(self, kind, value, trace):
        await asyncio.sleep(0)
        log.append("leave " + self.name + " " + (kind.__name__ if kind else "-"))
        return False

    def __del__(self):
        log.append("gone " + self.name)


async def give(value):
    await asyncio.sleep(0)
    return value


async def fail(text):
    await asyncio.sleep(0)
    raise ValueError(text)


def join(*parts, **named):
    return "/".join(str(part) for part in parts) + "".join(" %s=%s" % pair for pair in sorted(named.items()))


async def operands(n):
    first = [n]
    second = join(first, await give(n + 1), [n + 2], await give([n + 3]), last=await give("x" * n))
    third = join(await give(second), second, (await give(first))[0], key={n: await give({n})})
    first += [await give(1), await give(2)]
    return [first, second, third, await give(n) + await give(n * 2) * await give(3)]


async def errors(n):
    seen = []
    for number in range(n):
        try:
            seen.append(join(number, await give(number), await fail("no %d" % number), [number]))
        except ValueError as error:
            seen.append(str(error))
        finally:
            seen.append(await give("finally"))
        seen.append(join([number], await give("after")))
    return seen


async def nested(n):
    async with Resource("outer"):
        got = [await give(i) for i in range(n)]
        async with Resource("inner") as inner:
            got.append(inner.name + await give("!"))
            if n > 2:
                return got, await give("early")
        got.append(await give("late"))
    return got


async def walk(n):
    for i in range(n):
        yield join(i, await give(i * i), [await give("v")])


async def main():
    for n in (1, 3):
        print(await operands(n))
        print(await errors(n))
        print(await nested(n))
        print([item async for item in walk(n)], len(await asyncio.gather(operands(n), errors(n), nested(n))))
    task = asyncio.create_task(operands(5))
    await asyncio.sleep(0)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        print("cancelled")


asyncio.run(main())
print(log)
"""


@pytest.mark.integration
def test_operands_of_awaits_live_as_long_as_they_should(tmp_path, python_program_compiler, pcc_runtime_archive):
    assert_same_as_cpython(tmp_path, {"main.py": _PROGRAM}, python_program_compiler, pcc_runtime_archive)

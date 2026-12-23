"""Which sources bring the module that implements async generators."""

import pytest

from pcc.frontends.python.pipeline_import_scan import _source_uses_async_generators


@pytest.mark.parametrize("source", [
    "async def ticks():\n    yield 1\n",
    "async def ticks(): yield\n",
    "async def ticks():\n    got = yield 1\n",
    "async def ticks():\n    print((yield))\n",
    "def outside(source):\n    return (x async for x in source)\n",
    "def outside(source):\n    return (\n        x\n        async for x in source\n    )\n",
    "async def use(f, xs):\n    return (await f(x) for x in xs)\n",
    "async def use(f, xs):\n    return (\n        await f(x)\n        for x in xs\n    )\n",
    "async def use(source):\n    return await anext(source)\n",
    "first = aiter\n",
])
def test_source_needs_the_module(source):
    compile(source, "<source>", "exec")
    assert _source_uses_async_generators(source)


@pytest.mark.parametrize("source", [
    "def ticks():\n    yield 1\n",
    "async def use(source):\n    async for x in source:  # each\n        print(x)\n",
    "async def use(xs):\n    for x in xs:\n        await x\n",
    "async def use(gen):\n    raise RuntimeError(\"generator didn't yield\")\n",
    "# async for x in source\nlayer = 'async'\n",
])
def test_source_does_not_need_the_module(source):
    compile(source, "<source>", "exec")
    assert not _source_uses_async_generators(source)

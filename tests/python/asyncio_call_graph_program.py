"""asyncio's call graphs, and the names of the package's other modules.
Compared with CPython."""

import asyncio
import re


def shown(text):
    """``text`` with the addresses numbered and the paths of files cut."""
    found = {}
    text = re.sub(r"id=0x[0-9a-f]+", lambda match: "id=%d" % found.setdefault(match.group(), len(found)), text)
    return re.sub(r"File '[^']*/", "File '", text)


async def leaf(started, release):
    started.set()
    await release.wait()


async def middle(started, release):
    await leaf(started, release)


async def shielded(started, release):
    await asyncio.shield(asyncio.create_task(leaf(started, release), name="inner"))


async def suspended():
    for function in (middle, shielded):
        started = asyncio.Event()
        release = asyncio.Event()
        task = asyncio.create_task(function(started, release), name=function.__name__)
        await started.wait()
        await asyncio.sleep(0)
        graph = asyncio.capture_call_graph(task)
        print(type(graph).__name__, graph.future is task, [e.frame.f_code.co_name for e in graph.call_stack])
        print(graph.awaited_by)
        print(shown(asyncio.format_call_graph(task)))
        for limit in (0, 1, -1):
            print(limit, shown(asyncio.format_call_graph(task, limit=limit)))
        release.set()
        await task
        print(shown(asyncio.format_call_graph(task)))


def prints(depth):
    asyncio.print_call_graph(depth=depth)


class Recorder:
    def __init__(self):
        self.parts = []

    def write(self, text):
        self.parts.append(text)

    def flush(self):
        pass


def generator(file):
    yield asyncio.print_call_graph(file=file)


def in_function(file):
    for _ in generator(file):
        pass


async def numbers(file):
    in_function(file)
    yield 1


async def current(file):
    async for _ in numbers(file):
        pass


async def groups():
    file = Recorder()
    await current(file)
    print(shown("".join(file.parts)))

    async def report():
        file = Recorder()
        await current(file)
        return shown("".join(file.parts))

    async with asyncio.TaskGroup() as group:
        first = group.create_task(report(), name="first")
        group.create_task(asyncio.wait_for(first, 5), name="second")
    print(first.result())
    print(*await asyncio.gather(report()))
    file = Recorder()
    asyncio.print_call_graph(file=file, depth=2)
    print(shown("".join(file.parts)))
    print(len(asyncio.capture_call_graph(limit=1).call_stack), len(asyncio.capture_call_graph(limit=-1).call_stack))


def errors():
    try:
        asyncio.capture_call_graph()
    except RuntimeError as error:
        print(error)
    try:
        asyncio.capture_call_graph(5)
    except TypeError as error:
        print(error)


def modules():
    for name in ("base_futures", "base_subprocess", "base_tasks", "constants", "format_helpers", "graph", "log",
                 "mixins", "selector_events", "staggered", "trsock"):
        module = getattr(asyncio, name, None)
        print(name, getattr(module, "__name__", None))
    print(asyncio.log.logger.name)
    for name in ("FrameCallGraphEntry", "FutureCallGraph", "capture_call_graph", "format_call_graph", "print_call_graph"):
        print(name, name in asyncio.__all__, getattr(asyncio, name).__module__)
    try:
        import asyncio.windows_events as loop
    except ImportError as error:
        print(type(error).__name__, error)
    try:
        import asyncio.windows_utils as utils
    except ImportError as error:
        print(type(error).__name__, error)


asyncio.run(suspended())
asyncio.run(groups())
errors()
modules()

"""gather, shield, wait, as_completed, wait_for and Task: when children start,
in which order results arrive, and where errors and cancellation go."""
import asyncio
import contextvars


async def value(result, delay=0.0, log=None):
    if log is not None:
        log.append(("start", result))
    try:
        await asyncio.sleep(delay)
    except asyncio.CancelledError:
        if log is not None:
            log.append(("cancelled", result))
        raise
    if log is not None:
        log.append(("end", result))
    return result


async def fail(error, delay=0.0):
    await asyncio.sleep(delay)
    raise error


async def gathering():
    log = []
    future = asyncio.gather(value("a", 0.02, log), value("b", 0.01, log), value("c", 0, log))
    # A future at once, not a coroutine; the children start before it is awaited.
    print(isinstance(future, asyncio.Future), asyncio.iscoroutine(future), future.done(), log)
    await asyncio.sleep(0)
    print(log)
    print(await future, log)
    print(await asyncio.gather())
    task = asyncio.create_task(value(7))
    print(await asyncio.gather(task, task, value(8)))

    try:
        await asyncio.gather(value(1), fail(ValueError("first"), 0.001), fail(KeyError("second"), 0.002))
    except ValueError as error:
        print("ValueError", error)
    results = await asyncio.gather(value(1), fail(ValueError("kept")), value(3), return_exceptions=True)
    print(results)

    # An error leaves the other children running.
    log = []
    slow = asyncio.create_task(value("slow", 0.01, log))
    try:
        await asyncio.gather(slow, fail(OSError("stop")))
    except OSError as error:
        print("OSError", error, slow.done())
    print(await slow, log)

    # Cancelling the outer future cancels every child.
    log = []
    outer = asyncio.gather(value("x", 10, log), value("y", 10, log))
    await asyncio.sleep(0)
    print(outer.cancel())
    try:
        await outer
    except asyncio.CancelledError:
        print("cancelled", outer.cancelled(), log)
    # A cancelled child is an error of the gathering.
    child = asyncio.create_task(value("z", 10))
    outer = asyncio.gather(child, value("w"))
    await asyncio.sleep(0)
    child.cancel()
    try:
        await outer
    except asyncio.CancelledError:
        print("child cancelled", outer.cancelled())
    child = asyncio.create_task(value("z", 10))
    asyncio.get_running_loop().call_soon(child.cancel)
    print(await asyncio.gather(child, value("w"), return_exceptions=True))

    async def caller(log):
        await asyncio.gather(value("in", 10, log), value("too", 10, log))

    log = []
    task = asyncio.create_task(caller(log))
    await asyncio.sleep(0.001)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        print("caller cancelled", sorted(log))


async def shielding():
    log = []
    inner = asyncio.create_task(value("kept", 0.01, log))

    async def caller():
        return await asyncio.shield(inner)

    task = asyncio.create_task(caller())
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        print("caller cancelled", inner.done())
    print(await inner, log)
    print(await asyncio.shield(value(3)))
    try:
        await asyncio.shield(fail(LookupError("through")))
    except LookupError as error:
        print("LookupError", error)
    try:
        await asyncio.wait_for(asyncio.shield(slow := asyncio.create_task(value("late", 0.02))), 0.001)
    except TimeoutError:
        print("timed out", slow.done(), await slow)


async def waiting():
    tasks = [asyncio.create_task(value(name, delay)) for name, delay in (("a", 0.03), ("b", 0.001), ("c", 0.03))]
    done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    print([task.result() for task in done], len(pending))
    done, pending = await asyncio.wait(tasks, timeout=0.001)
    print(len(done), len(pending))
    done, pending = await asyncio.wait(tasks)
    print(sorted(task.result() for task in done), len(pending))
    failing = asyncio.create_task(fail(ValueError("bad")))
    other = asyncio.create_task(value("other", 0.02))
    done, pending = await asyncio.wait({failing, other}, return_when=asyncio.FIRST_EXCEPTION)
    print([repr(task.exception()) for task in done], len(pending))
    await other
    for wrong in ([], [value(1)]):
        try:
            await asyncio.wait(wrong)
        except (ValueError, TypeError) as error:
            print(type(error).__name__, error)
            for coroutine in wrong:
                coroutine.close()


async def completing():
    order = []
    for future in asyncio.as_completed([value("slow", 0.02), value("fast", 0.001), value("now")]):
        order.append(await future)
    print(order)
    order = []
    tasks = {asyncio.create_task(value(name, delay)): name for name, delay in (("2nd", 0.01), ("1st", 0))}
    async for task in asyncio.as_completed(tasks):
        order.append((tasks[task], task.result()))
    print(order)
    try:
        for future in asyncio.as_completed([value(1), value(2, 0.05)], timeout=0.01):
            print(await future)
    except TimeoutError:
        print("timed out")


async def tasks():
    async def deep():
        await asyncio.sleep(10)

    task = asyncio.create_task(deep(), name="deep one")
    print(task.get_name(), task.done(), task.cancelling(), asyncio.current_task() in asyncio.all_tasks(),
          len(asyncio.all_tasks()))
    await asyncio.sleep(0)
    print(task.cancel("why"), task.cancelling(), task.cancel(), task.cancelling(), task.uncancel())
    try:
        await task
    except asyncio.CancelledError as error:
        print("cancelled", error.args, task.cancelled(), task.cancel())
    for call in (task.result, task.exception):
        try:
            call()
        except asyncio.CancelledError:
            print("CancelledError")

    async def stubborn():
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            return "finished anyway"

    task = asyncio.create_task(stubborn())
    await asyncio.sleep(0)
    task.cancel()
    print(await task, task.cancelled(), task.cancelling())

    # Each task works in a copy of the context.
    variable = contextvars.ContextVar("variable", default="none")

    async def setting(text):
        variable.set(text)
        await asyncio.sleep(0)
        return variable.get()

    print(await asyncio.gather(setting("one"), setting("two")), variable.get())
    context = contextvars.copy_context()
    print(await asyncio.create_task(setting("three"), context=context), variable.get(), context[variable])

    async def odd():
        class Bad:
            def __await__(self):
                yield 5

        await Bad()

    try:
        await asyncio.create_task(odd())
    except RuntimeError as error:
        print("RuntimeError", str(error).startswith("Task got bad yield: 5"))
    try:
        asyncio.create_task(5)
    except TypeError as error:
        print("TypeError", error)

    # An eager task that never waits is done when it is created.
    log = []
    loop = asyncio.get_running_loop()
    loop.set_task_factory(asyncio.eager_task_factory)

    async def quick():
        log.append("ran")
        return 5

    eager = asyncio.create_task(quick())
    print(eager.done(), eager.result(), log)
    waiting = asyncio.create_task(value(6))
    print(waiting.done(), await waiting)
    loop.set_task_factory(None)
    print(await asyncio.ensure_future(value(9)), asyncio.ensure_future(waiting) is waiting)


async def futures():
    loop = asyncio.get_running_loop()
    future = loop.create_future()
    log = []
    future.add_done_callback(lambda done: log.append(("called", done.result())))

    def removed(done):
        log.append("removed")

    future.add_done_callback(removed)
    print(future.remove_done_callback(removed), future.done())
    for call in (future.result, future.exception):
        try:
            call()
        except asyncio.InvalidStateError as error:
            print("InvalidStateError", error)
    future.set_result(1)
    print(log, future.done(), future.result(), future.exception(), await future)
    await asyncio.sleep(0)
    print(log)
    for call in (lambda: future.set_result(2), lambda: future.set_exception(ValueError())):
        try:
            call()
        except asyncio.InvalidStateError as error:
            print("InvalidStateError", error)
    failed = asyncio.Future()
    failed.set_exception(ValueError("late"))
    try:
        await failed
    except ValueError as error:
        print("ValueError", error, failed.exception() is error)
    wrong = asyncio.Future()
    try:
        wrong.set_exception(5)
    except TypeError as error:
        print("TypeError", error)
    wrong.set_exception(StopIteration())
    print(repr(wrong.exception()), repr(wrong.exception().__cause__))
    print(asyncio.isfuture(future), asyncio.isfuture(5), asyncio.iscoroutine(5))
    coroutine = value(1)
    print(asyncio.iscoroutine(coroutine), asyncio.isfuture(coroutine))
    coroutine.close()
    handle = loop.call_later(10, print, "never")
    print(handle.cancelled(), handle.when() > loop.time(), handle.cancel(), handle.cancelled())


async def groups():
    async with asyncio.TaskGroup() as group:
        first = group.create_task(value(1))
        second = group.create_task(value(2, 0.001))
    print(first.result(), second.result())
    try:
        async with asyncio.TaskGroup() as group:
            group.create_task(fail(ValueError("one")))
            group.create_task(fail(TypeError("two")))
            group.create_task(value("cut", 10))
    except* ValueError as errors:
        print("ValueError", errors.exceptions)
    except* TypeError as errors:
        print("TypeError", errors.exceptions)
    try:
        async with asyncio.timeout(0.01) as scope:
            await asyncio.sleep(10)
    except TimeoutError:
        print("timed out", scope.expired())
    try:
        async with asyncio.timeout(None) as scope:
            scope.reschedule(asyncio.get_running_loop().time() + 0.005)
            await asyncio.gather(value(1, 10), value(2, 10))
    except TimeoutError:
        print("rescheduled", scope.expired())


for scenario in (gathering, shielding, waiting, completing, tasks, futures, groups):
    print("==", scenario.__name__)
    asyncio.run(scenario())

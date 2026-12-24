"""Runner, threads and the loop's own methods: executors, calls from other
threads, debug mode, error reports, signals and asynchronous generators."""
import asyncio
import concurrent.futures
import contextvars
import functools
import os
import signal
import sys
import threading
import time

variable = contextvars.ContextVar("variable", default="unset")


async def answer(value=42):
    await asyncio.sleep(0)
    return value


def runners():
    with asyncio.Runner() as runner:
        print(runner.run(answer()), runner.run(answer(1)), runner.get_loop().is_running())
        loop = runner.get_loop()

        async def set_variable(value):
            variable.set(value)
            return asyncio.get_running_loop() is loop

        context = contextvars.copy_context()
        print(runner.run(set_variable("kept"), context=context), variable.get(), context[variable])
        try:
            runner.run(5)
        except TypeError as error:
            print("TypeError", error)
    print(loop.is_closed())
    try:
        runner.run(coroutine := answer())
    except RuntimeError as error:
        print("RuntimeError", error)
    coroutine.close()

    async def nested():
        coroutine = answer()
        try:
            asyncio.run(coroutine)
        except RuntimeError as error:
            print("RuntimeError", error)
        finally:
            coroutine.close()

    asyncio.run(nested())
    try:
        asyncio.get_running_loop()
    except RuntimeError as error:
        print("RuntimeError", error)

    # run() cancels what is left and waits for it.
    async def leaves():
        async def left():
            try:
                await asyncio.sleep(10)
            finally:
                print("left task cancelled")

        asyncio.create_task(left())
        await asyncio.sleep(0)
        return "main done"

    print(asyncio.run(leaves()))
    print(asyncio.run(answer(3), debug=True), type(asyncio.new_event_loop()).__name__ != "")


async def threads():
    loop = asyncio.get_running_loop()
    main = threading.get_ident()
    variable.set("copied")

    def work(value, *, scale):
        return value * scale, threading.get_ident() != main, variable.get()

    print(await asyncio.to_thread(work, 6, scale=7))

    def broken():
        raise LookupError("in thread")

    try:
        await asyncio.to_thread(broken)
    except LookupError as error:
        print("LookupError", error)
    # The loop serves other tasks while a thread works.
    ticked = threading.Event()

    async def ticking():
        for _ in range(6):
            await asyncio.sleep(0.001)
        ticked.set()

    ticker = asyncio.create_task(ticking())
    print(await asyncio.to_thread(ticked.wait, 30), ticker.done())
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = await asyncio.gather(*[loop.run_in_executor(pool, pow, 2, n) for n in range(5)])
        print(results)
        future = pool.submit(pow, 3, 2)
        print(await asyncio.wrap_future(future))
    print(await loop.run_in_executor(None, functools.partial(int, "ff", base=16)))

    # Calls from another thread wake the loop.
    woken = asyncio.Event()

    def outside():
        time.sleep(0.02)
        loop.call_soon_threadsafe(woken.set)

    thread = threading.Thread(target=outside)
    started = time.monotonic()
    thread.start()
    await asyncio.wait_for(woken.wait(), 5)
    print("woken", time.monotonic() - started < 0.9)
    thread.join()

    results = []

    def submits():
        results.append(asyncio.run_coroutine_threadsafe(answer("from a thread"), loop).result(5))
        failing = asyncio.run_coroutine_threadsafe(asyncio.wait_for(asyncio.sleep(5), 0.001), loop)
        results.append(repr(failing.exception(5)))
        slow = asyncio.run_coroutine_threadsafe(asyncio.sleep(5), loop)
        results.append(slow.cancel())

    thread = threading.Thread(target=submits)
    thread.start()
    while thread.is_alive():
        await asyncio.sleep(0.001)
    print(results)

    # Loops in other threads run beside this one.
    def own_loop(value):
        return asyncio.run(answer(value))

    print(await asyncio.gather(*[asyncio.to_thread(own_loop, value) for value in range(4)]))
    order = []
    done = asyncio.Event()

    def many():
        for index in range(200):
            loop.call_soon_threadsafe(order.append, index)
        loop.call_soon_threadsafe(done.set)

    thread = threading.Thread(target=many)
    thread.start()
    await done.wait()
    thread.join()
    print(order == list(range(200)))


async def loop_methods():
    loop = asyncio.get_running_loop()
    order = []
    loop.call_soon(order.append, "soon")
    loop.call_later(0.002, order.append, "later")
    loop.call_at(loop.time() + 0.001, order.append, "at")
    cancelled = loop.call_soon(order.append, "never")
    cancelled.cancel()
    await asyncio.sleep(0.01)
    print(order, loop.is_running(), loop.is_closed(), loop.get_debug())
    reports = []
    loop.set_exception_handler(lambda loop, context: reports.append((context["message"], repr(context["exception"]))))
    print(loop.get_exception_handler() is not None)
    loop.call_soon(int, "no number")
    await asyncio.sleep(0)
    lost = loop.create_future()
    lost.set_exception(ValueError("nobody asks"))
    del lost
    for message, error in reports:
        print(message.partition(" int")[0], error)
    loop.set_exception_handler(None)
    try:
        loop.set_exception_handler(5)
    except TypeError as error:
        print("TypeError", error)
    for call in (loop.run_forever, loop.close):
        try:
            call()
        except RuntimeError as error:
            print("RuntimeError", error)
    if sys.platform != "win32":
        arrived = asyncio.Event()
        loop.add_signal_handler(signal.SIGUSR1, arrived.set)
        os.kill(os.getpid(), signal.SIGUSR1)
        await asyncio.wait_for(arrived.wait(), 5)
        print("signal", loop.remove_signal_handler(signal.SIGUSR1), loop.remove_signal_handler(signal.SIGUSR1))


def own_loops():
    loop = asyncio.new_event_loop()
    print(loop.run_until_complete(answer()), loop.run_until_complete(asyncio.ensure_future(answer(2), loop=loop)))
    loop.call_soon(loop.stop)
    loop.run_forever()
    future = loop.create_future()
    loop.call_later(0.001, future.set_result, "set")
    print(loop.run_until_complete(future), loop.is_running())
    endless = loop.create_future()
    loop.call_soon(loop.stop)
    try:
        loop.run_until_complete(endless)
    except RuntimeError as error:
        print("RuntimeError", error)
    loop.close()
    print(loop.is_closed())
    try:
        loop.call_soon(print)
    except RuntimeError as error:
        print("RuntimeError", error)
    coroutine = answer()
    try:
        loop.run_until_complete(coroutine)
    except RuntimeError as error:
        print("RuntimeError", error)
    coroutine.close()
    try:
        asyncio.get_event_loop()
    except RuntimeError as error:
        print("RuntimeError", error)
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    print(asyncio.get_event_loop() is loop)
    asyncio.set_event_loop(None)
    loop.close()
    # Debug mode refuses calls from other threads.
    loop = asyncio.new_event_loop()
    loop.set_debug(True)
    refused = []

    async def debugged():
        def call():
            try:
                loop.call_soon(print)
            except RuntimeError as error:
                refused.append(str(error))

        await asyncio.to_thread(call)

    loop.run_until_complete(debugged())
    loop.run_until_complete(loop.shutdown_default_executor())
    loop.close()
    print(refused)

    class Interrupted(KeyboardInterrupt):
        pass

    async def interrupts():
        raise Interrupted

    try:
        asyncio.run(interrupts())
    except KeyboardInterrupt as error:
        print(type(error).__name__)


async def generators():
    async def numbers():
        try:
            for number in range(10):
                yield number
        finally:
            await asyncio.sleep(0)
            print("generator closed")

    async for number in numbers():
        if number == 2:
            break
    # The loop closes the abandoned generator in a task of its own, which
    # takes three turns of the loop.
    for _ in range(3):
        await asyncio.sleep(0)
    print("after")
    kept = numbers()
    print(await anext(kept), await anext(kept))
    return kept


for scenario in (runners, own_loops):
    print("==", scenario.__name__)
    scenario()
for scenario in (threads, loop_methods, generators):
    print("==", scenario.__name__)
    asyncio.run(scenario())

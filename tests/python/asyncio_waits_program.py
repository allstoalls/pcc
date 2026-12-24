"""Event.wait, wait_for, timeout, and signals that arrive while a loop is
idle or waits for a socket."""
import asyncio
import contextvars
import os
import signal
import time

setting = contextvars.ContextVar("setting", default="unset")


async def event_waits():
    # Several waiters wake in order, also when clear() follows set().
    event = asyncio.Event()
    order = []

    async def waiter(name):
        order.append((name, await event.wait()))

    tasks = [asyncio.create_task(waiter(name)) for name in "abc"]
    await asyncio.sleep(0)
    print(order, event.is_set())
    event.set()
    event.clear()
    await asyncio.gather(*tasks)
    print(order, event.is_set())
    event.set()
    print(await event.wait(), event.is_set())
    event.clear()
    return event


event = asyncio.run(event_waits())


async def other_loop():
    cancelled = asyncio.Event()
    task = asyncio.create_task(cancelled.wait())
    await asyncio.sleep(0)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        print("cancelled wait")
    cancelled.set()
    # The first loop that waited owns the event.
    waiting = asyncio.create_task(event.wait())
    try:
        await waiting
    except RuntimeError as error:
        print("RuntimeError", str(error).endswith("is bound to a different event loop"))
    else:
        print("no error")


asyncio.run(other_loop())


async def wait_for():
    never = asyncio.Event()
    for timeout in (0.02, 0, -1):
        try:
            print("result", await asyncio.wait_for(never.wait(), timeout))
        except TimeoutError as error:
            print("timeout", timeout, repr(str(error)), type(error.__cause__).__name__)
    print("cancelling", asyncio.current_task().cancelling())

    # A coroutine that is out of time before it starts does not start.
    started = []

    async def start():
        started.append(1)
        return "done"

    try:
        print(await asyncio.wait_for(start(), 0))
    except TimeoutError:
        print("not started", started)
    print(await asyncio.wait_for(start(), 1), await asyncio.wait_for(start(), None))

    # A coroutine runs in the caller's task and context.
    async def inside():
        setting.set("inside")
        return asyncio.current_task()

    print(await asyncio.wait_for(inside(), 1) is asyncio.current_task(), setting.get())

    # A finished future gives its result whatever the timeout.
    future = asyncio.get_running_loop().create_future()
    future.set_result("ready")
    print(await asyncio.wait_for(future, 0))

    # A coroutine that suppresses the cancellation gives its value.
    async def stubborn():
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            return "suppressed"

    print(await asyncio.wait_for(stubborn(), 0.01))

    async def fails(error):
        raise error

    for error in (KeyError("inner"), TimeoutError("mine")):
        try:
            await asyncio.wait_for(fails(error), 1)
        except (KeyError, TimeoutError) as caught:
            print(type(caught).__name__, caught, caught is error, caught.__cause__)

    # Cancelling the task that waits cancels what it waits for.
    seen = []

    async def victim():
        try:
            await asyncio.sleep(10)
        finally:
            seen.append("cleanup")

    task = asyncio.create_task(asyncio.wait_for(victim(), 5))
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    task.cancel("stop")
    try:
        await task
    except asyncio.CancelledError as error:
        print("cancelled", error.args, seen)


asyncio.run(wait_for())


async def timeouts():
    loop = asyncio.get_running_loop()
    limit = asyncio.timeout(0.02)
    print(repr(limit), limit.expired())
    try:
        async with limit:
            print(repr(limit)[:23], limit.when() > loop.time())
            await asyncio.sleep(10)
    except TimeoutError as error:
        print("TimeoutError", type(error.__cause__).__name__, limit.expired(), repr(limit))

    async with asyncio.timeout(None) as limit:
        print(repr(limit), limit.when())
        limit.reschedule(loop.time() + 60)
        await asyncio.sleep(0)
    print(repr(limit), limit.expired())
    for action in (lambda: limit.reschedule(None), lambda: asyncio.timeout(1).reschedule(None)):
        try:
            action()
        except RuntimeError as error:
            print("RuntimeError", error)

    # The outer deadline passes while the inner block still has time.
    try:
        async with asyncio.timeout_at(loop.time() + 0.02) as outer:
            try:
                async with asyncio.timeout(10) as inner:
                    await asyncio.sleep(10)
            finally:
                print("inner", inner.expired())
    except TimeoutError:
        print("outer", outer.expired())

    # An error raised while the block handles the cancellation.
    try:
        async with asyncio.timeout(0.01):
            try:
                await asyncio.sleep(10)
            finally:
                raise KeyError("handler")
    except KeyError as error:
        print("KeyError", error, type(error.__context__).__name__, type(error.__context__.__cause__).__name__)


asyncio.run(timeouts())


async def idle_signal():
    # The loop sleeps with nothing but a far timer.
    loop = asyncio.get_running_loop()
    arrived = asyncio.Event()
    seen = []

    def on_alarm(name):
        seen.append(name)
        arrived.set()

    loop.add_signal_handler(signal.SIGALRM, on_alarm, "idle")
    start = time.monotonic()
    signal.alarm(1)
    await asyncio.wait_for(arrived.wait(), 60)
    print(seen, time.monotonic() - start < 30)

    # The loop waits for a socket that nobody connects to.
    async def serve(reader, writer):
        writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    arrived.clear()
    loop.add_signal_handler(signal.SIGALRM, on_alarm, "socket")
    start = time.monotonic()
    signal.alarm(1)
    await asyncio.wait_for(arrived.wait(), 60)
    print(seen, time.monotonic() - start < 30)
    server.close()
    print(loop.remove_signal_handler(signal.SIGALRM))


asyncio.run(idle_signal())


async def interrupted_sleep():
    start = time.monotonic()
    signal.signal(signal.SIGALRM, lambda number, frame: os.kill(os.getpid(), signal.SIGINT))
    signal.alarm(1)
    try:
        await asyncio.sleep(60)
    except asyncio.CancelledError:
        print("cancelled early", time.monotonic() - start < 30)
        raise


# A program that a shell starts in the background inherits an ignored SIGINT.
signal.signal(signal.SIGINT, signal.default_int_handler)
try:
    asyncio.run(interrupted_sleep())
except KeyboardInterrupt:
    print("KeyboardInterrupt")


# An error of a signal handler ends the wait and the loop.
class Alarm(Exception):
    pass


def ring(number, frame):
    raise Alarm("rang")


signal.signal(signal.SIGALRM, ring)
start = time.monotonic()
signal.alarm(1)
try:
    asyncio.run(asyncio.sleep(60))
except Alarm as error:
    print("Alarm", error, time.monotonic() - start < 30)

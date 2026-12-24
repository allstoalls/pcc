"""asyncio event loops in virtual threads; pcc.virtual_thread is a pcc extension."""

import asyncio
import contextvars
import os
import signal
import threading
import time

import pcc.virtual_thread as vt
from pcc.virtual_thread import event_loop


async def ticks(name, count, seen):
    for number in range(count):
        await asyncio.sleep(0.01)
        seen.append(name + str(number))
    return name


# asyncio.run() in an ordinary thread, and what the coroutine sees.

async def main():
    loop = asyncio.get_running_loop()
    future = loop.create_future()
    loop.call_soon(future.set_result, "called")
    loop.call_later(0.01, print, "timer")
    seen = []
    print(await future, await asyncio.gather(ticks("a", 2, seen), ticks("b", 2, seen)))
    print(len(seen), vt.current() is not None, loop.is_running())
    return "result"


def plain():
    print(asyncio.run(main(), loop_factory=vt.event_loop))
    print(asyncio.run(main()), "in the default loop", vt.current())


async def raises():
    try:
        await asyncio.sleep(0)
        raise LookupError("from main")
    finally:
        print("finally")


async def limited():
    try:
        async with asyncio.timeout(0.02):
            await asyncio.sleep(30)
    except TimeoutError:
        print("timeout")
    child = asyncio.create_task(asyncio.sleep(30))
    await asyncio.sleep(0)
    child.cancel("reason")
    try:
        await child
    except asyncio.CancelledError as error:
        print("cancelled", error.args)


async def leaves_work():
    async def left():
        try:
            await asyncio.sleep(30)
        finally:
            await asyncio.sleep(0.01)
            print("cleaned")

    async def numbers():
        try:
            yield 1
            yield 2
        finally:
            await asyncio.sleep(0.01)
            print("generator closed")

    asyncio.create_task(left())
    async for number in numbers():
        print(number)
        break


def errors():
    try:
        asyncio.run(raises(), loop_factory=vt.event_loop)
    except LookupError as error:
        print("raised", error)
    asyncio.run(limited(), loop_factory=vt.event_loop)
    asyncio.run(leaves_work(), loop_factory=event_loop)

    async def leave():
        raise SystemExit(3)

    try:
        asyncio.run(leave(), loop_factory=vt.event_loop)
    except SystemExit as error:
        print("exit", error.code)

    async def nested():
        coroutine = asyncio.sleep(0)
        try:
            asyncio.run(coroutine, loop_factory=vt.event_loop)
        except RuntimeError as error:
            print(error)
        coroutine.close()

    asyncio.run(nested(), loop_factory=vt.event_loop)


# Loops and virtual threads share one carrier.

def count(name, order):
    for number in range(3):
        vt.sleep_current(10)
        order.append(name)


def runs_loop(name, order):
    async def work():
        for number in range(3):
            await asyncio.sleep(0.01)
            order.append(name)
        return name

    value = asyncio.run(work(), loop_factory=vt.event_loop)
    order.append(value + " ended")


def one_carrier():
    order = []
    threads = [vt.spawn(runs_loop, "first", order), vt.spawn(count, "plain", order),
               vt.spawn(runs_loop, "second", order), vt.spawn(count, "other", order)]
    vt.carrier_pool_start(1)
    while any([vt.outcome(thread) == vt.OUTCOME_PENDING for thread in threads]):
        time.sleep(0.001)
    vt.carrier_pool_stop()
    print([vt.exception(thread) for thread in threads])
    print({name: order.count(name) for name in ("first", "second", "plain", "other")})
    # None of them waited for another one's end.
    print(max([order.index(name) for name in ("first", "second", "plain", "other")])
          < order.index("first ended"))


# TCP between a loop and a plain virtual thread.

def echo_client(port, answers):
    connection = vt.tcp_connect("127.0.0.1", port, 5000)
    for text in (b"one", b"two"):
        vt.tcp_send_all(connection, text, 5000)
        answers.append(vt.tcp_recv(connection, 100, 5000))
    vt.tcp_close(connection)


def echo_server(listener):
    connection = vt.tcp_accept(listener, 5000)
    while True:
        data = vt.tcp_recv(connection, 100, 5000)
        if not data:
            break
        vt.tcp_send_all(connection, data.upper(), 5000)
    vt.tcp_close(connection)


async def serve(answers):
    done = asyncio.Event()

    async def handle(reader, writer):
        while data := await reader.read(100):
            writer.write(data[::-1])
            await writer.drain()
        writer.close()
        done.set()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    vt.spawn(echo_client, server.sockets[0].getsockname()[1], answers)
    await done.wait()
    server.close()
    await server.wait_closed()


def tcp():
    answers = []
    asyncio.run(serve(answers), loop_factory=vt.event_loop)
    print(answers)


# Functions that the loop hands to other virtual threads.

name = contextvars.ContextVar("name", default="unset")


def naps(milliseconds, text="nap"):
    vt.sleep_current(milliseconds)
    return text, name.get()


def fails():
    vt.sleep_current(1)
    raise KeyError("in the function")


async def executor():
    name.set("main")
    started = time.monotonic()
    results = await asyncio.gather(*[asyncio.to_thread(naps, 50) for _ in range(200)])
    print(len(results), results[0], time.monotonic() - started < 5)
    print(await asyncio.to_thread(naps, 1, text="keyword"))
    loop = asyncio.get_running_loop()
    print(await loop.run_in_executor(None, naps, 1))
    try:
        await asyncio.to_thread(fails)
    except KeyError as error:
        print("KeyError", error)
    print(name.get())


def asks(loop, answers):
    async def answer(number):
        await asyncio.sleep(0.01)
        return number * 2

    future = asyncio.run_coroutine_threadsafe(answer(21), loop)
    answers.append(future.result())
    answers.append(asyncio.run_coroutine_threadsafe(answer(4), loop).result(5))

    async def broken():
        raise ValueError("no answer")

    try:
        asyncio.run_coroutine_threadsafe(broken(), loop).result()
    except ValueError as error:
        answers.append(str(error))
    loop.call_soon_threadsafe(answers.append, "called")


async def answers_threads():
    loop = asyncio.get_running_loop()
    answers = []
    vt.spawn(asks, loop, answers)
    ordinary = threading.Thread(target=asks, args=(loop, answers))
    ordinary.start()
    while len(answers) < 8:
        await asyncio.sleep(0.001)
    ordinary.join()
    print(sorted([str(answer) for answer in answers]))


def functions():
    asyncio.run(executor(), loop_factory=vt.event_loop)
    asyncio.run(answers_threads(), loop_factory=vt.event_loop)


# Runner, in an ordinary thread and in a virtual one.

async def increment():
    name.set(name.get() + "+")
    await asyncio.sleep(0.001)
    return name.get()


def runs_runner(results):
    with asyncio.Runner(loop_factory=vt.event_loop) as runner:
        results.append(runner.run(increment()))
        results.append(runner.run(increment()))
        results.append(runner.get_loop().is_closed())
    try:
        runner.run(increment())
    except RuntimeError as error:
        results.append(str(error))


def runner():
    results = []
    runs_runner(results)
    print(results)
    results = []
    with vt.scope() as scope:
        scope.spawn(runs_runner, results)
    print(results)


# A loop that the program runs itself.

async def value():
    await asyncio.sleep(0.001)
    return "value"


def runs_by_hand(results):
    loop = vt.event_loop()
    try:
        results.append(vt.call(loop.run_until_complete, value()))
    finally:
        loop.close()
    results.append(loop.is_closed())


def by_hand():
    results = []
    with vt.scope() as scope:
        scope.spawn(runs_by_hand, results)
    print(results)


# A cancelled virtual thread ends its loop.

def waits_forever(events):
    async def forever():
        try:
            events.append("started")
            await asyncio.sleep(60)
        finally:
            await asyncio.sleep(0.01)
            events.append("task cleaned")

    try:
        asyncio.run(forever(), loop_factory=vt.event_loop)
    finally:
        events.append("run ended")


def cancels(events):
    thread = vt.spawn(waits_forever, events)
    while not events:
        vt.sleep_current(1)
    vt.cancel(thread)
    while vt.outcome(thread) == vt.OUTCOME_PENDING:
        vt.sleep_current(1)
    events.append(vt.outcome(thread) == vt.OUTCOME_CANCELLED)


def cancellation():
    events = []
    with vt.scope() as scope:
        scope.spawn(cancels, events)
    print(events)


# Signals reach the main thread, which waits for the loop.

async def interrupted():
    asyncio.get_running_loop().call_later(0.02, os.kill, os.getpid(), signal.SIGINT)
    try:
        await asyncio.sleep(60)
    finally:
        print("interrupted")


async def handles_signal():
    loop = asyncio.get_running_loop()
    received = asyncio.Event()
    loop.add_signal_handler(signal.SIGUSR1, received.set)
    os.kill(os.getpid(), signal.SIGUSR1)
    await received.wait()
    print("handled", loop.remove_signal_handler(signal.SIGUSR1))


def signals():
    asyncio.run(handles_signal(), loop_factory=vt.event_loop)
    # A program that a shell starts in the background inherits an ignored SIGINT.
    signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        asyncio.run(interrupted(), loop_factory=vt.event_loop)
    except KeyboardInterrupt:
        print("KeyboardInterrupt")
    print(signal.getsignal(signal.SIGINT) is signal.default_int_handler)


for part in (plain, errors, one_carrier, tcp, functions, runner, by_hand, cancellation, signals):
    print("--", part.__name__)
    part()

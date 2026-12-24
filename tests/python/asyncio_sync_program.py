"""asyncio's locks, conditions, semaphores, barriers and queues: who waits,
who wakes first, and what a cancelled or timed-out wait leaves behind."""
import asyncio
from asyncio import Lock, Queue


async def locks():
    lock = Lock()
    order = []

    async def worker(name, delay):
        async with lock:
            order.append(name)
            await asyncio.sleep(delay)

    first = asyncio.create_task(worker("a", 0.01))
    rest = [asyncio.create_task(worker(name, 0)) for name in "bcd"]
    await asyncio.sleep(0)
    print(lock.locked(), repr(lock).endswith("[locked, waiters:3]>"))
    # A cancelled waiter leaves the line; the ones behind it keep their order.
    rest[1].cancel()
    print(await asyncio.gather(first, *rest, return_exceptions=True), order)
    print(lock.locked(), repr(lock).endswith("[unlocked]>"))
    try:
        lock.release()
    except RuntimeError as error:
        print("RuntimeError", error)

    await lock.acquire()
    try:
        await asyncio.wait_for(lock.acquire(), 0.01)
    except TimeoutError:
        print("timed out", lock.locked())
    lock.release()
    print(await asyncio.wait_for(lock.acquire(), 1))
    lock.release()

    # The lock is not lost when its new owner is cancelled as it wakes.
    await lock.acquire()
    owner = asyncio.create_task(lock.acquire())
    after = asyncio.create_task(lock.acquire())
    await asyncio.sleep(0)
    lock.release()
    owner.cancel()
    print(await asyncio.gather(owner, after, return_exceptions=True), lock.locked())
    try:
        with lock:
            pass
    except TypeError as error:
        print("TypeError", "'async with'" in str(error))


async def conditions():
    condition = asyncio.Condition()
    items = []
    order = []

    async def consumer(name):
        async with condition:
            result = await condition.wait_for(lambda: items)
            order.append((name, bool(result), items.pop(0)))

    tasks = [asyncio.create_task(consumer(name)) for name in "xyz"]
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    async with condition:
        items.append(1)
        condition.notify()
    await asyncio.sleep(0.01)
    print(order, condition.locked())
    async with condition:
        items.extend([2, 3])
        condition.notify_all()
    await asyncio.gather(*tasks)
    print(order)
    for call in (condition.notify, condition.notify_all):
        try:
            call()
        except RuntimeError as error:
            print("RuntimeError", error)
    try:
        await condition.wait()
    except RuntimeError as error:
        print("RuntimeError", error)

    async def cancelled():
        async with condition:
            try:
                await condition.wait()
            finally:
                print("reacquired", condition.locked())

    task = asyncio.create_task(cancelled())
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        print("cancelled", condition.locked())


async def semaphores():
    running = 0
    most = 0
    semaphore = asyncio.Semaphore(2)

    async def limited():
        nonlocal running, most
        async with semaphore:
            running += 1
            most = max(most, running)
            await asyncio.sleep(0.001)
            running -= 1

    await asyncio.gather(*[limited() for _ in range(7)])
    print(most, semaphore.locked(), repr(semaphore).endswith("[unlocked, value:2]>"))
    try:
        asyncio.Semaphore(-1)
    except ValueError as error:
        print("ValueError", error)
    bounded = asyncio.BoundedSemaphore(1)
    await bounded.acquire()
    print(bounded.locked())
    bounded.release()
    try:
        bounded.release()
    except ValueError as error:
        print("ValueError", error)
    order = []
    single = asyncio.Semaphore(0)

    async def waiter(name):
        await single.acquire()
        order.append(name)

    tasks = [asyncio.create_task(waiter(name)) for name in "abc"]
    await asyncio.sleep(0)
    tasks[0].cancel()
    single.release()
    single.release()
    await asyncio.gather(*tasks, return_exceptions=True)
    print(order)


async def barriers():
    barrier = asyncio.Barrier(3)

    async def member():
        async with barrier as position:
            return position

    print(sorted(await asyncio.gather(*[member() for _ in range(3)])), barrier.n_waiting, barrier.broken)
    waiting = [asyncio.create_task(barrier.wait()) for _ in range(2)]
    await asyncio.sleep(0)
    print(barrier.n_waiting, barrier.parties)
    await barrier.abort()
    for result in await asyncio.gather(*waiting, return_exceptions=True):
        print(type(result).__name__, result, isinstance(result, RuntimeError))
    print(barrier.broken)
    await barrier.reset()
    print(barrier.broken)
    reset = asyncio.create_task(barrier.wait())
    await asyncio.sleep(0)
    await barrier.reset()
    try:
        await reset
    except asyncio.BrokenBarrierError as error:
        print("BrokenBarrierError", error)
    try:
        asyncio.Barrier(0)
    except ValueError as error:
        print("ValueError", error)


async def queues():
    queue = Queue(maxsize=2)
    log = []

    async def producer():
        for item in range(5):
            await queue.put(item)
            log.append(("put", item, queue.qsize()))

    async def consumer():
        for _ in range(5):
            await asyncio.sleep(0.001)
            log.append(("get", await queue.get()))
            queue.task_done()

    await asyncio.gather(producer(), consumer())
    print(log)
    await queue.join()
    print(queue.empty(), queue.full(), queue.maxsize)
    try:
        queue.get_nowait()
    except asyncio.QueueEmpty as error:
        print("QueueEmpty", repr(error))
    queue.put_nowait(1)
    queue.put_nowait(2)
    try:
        queue.put_nowait(3)
    except asyncio.QueueFull as error:
        print("QueueFull", repr(error), queue)
    try:
        await asyncio.wait_for(queue.put(3), 0.01)
    except TimeoutError:
        print("put timed out", queue.qsize())
    print(await queue.get(), await queue.get())
    getter = asyncio.create_task(queue.get())
    await asyncio.sleep(0)
    getter.cancel()
    await asyncio.sleep(0)
    await queue.put("kept")
    print(getter.cancelled(), queue.get_nowait())
    try:
        for _ in range(4):
            queue.task_done()
    except ValueError as error:
        print("ValueError", error)

    heap = asyncio.PriorityQueue()
    for item in (3, 1, 2):
        heap.put_nowait(item)
    stack = asyncio.LifoQueue()
    for item in "abc":
        stack.put_nowait(item)
    print([heap.get_nowait() for _ in range(3)], [stack.get_nowait() for _ in range(3)])

    # join() waits for the work, not for the queue to be empty.
    work = Queue()
    work.put_nowait("job")
    joined = asyncio.create_task(work.join())
    await work.get()
    await asyncio.sleep(0)
    print("joined", joined.done())
    work.task_done()
    await joined

    closing = Queue()
    closing.put_nowait("last")
    closing.shutdown()
    try:
        closing.put_nowait("late")
    except asyncio.QueueShutDown as error:
        print("QueueShutDown", repr(error))
    print(await closing.get())
    try:
        await closing.get()
    except asyncio.QueueShutDown:
        print("shut down")
    blocked = Queue()
    getter = asyncio.create_task(blocked.get())
    await asyncio.sleep(0)
    blocked.shutdown(immediate=True)
    print(type((await asyncio.gather(getter, return_exceptions=True))[0]).__name__)


for scenario in (locks, conditions, semaphores, barriers, queues):
    print("==", scenario.__name__)
    asyncio.run(scenario())

# A lock belongs to the first loop that had to wait for it.
shared = Lock()


async def contend():
    async with shared:
        try:
            await asyncio.wait_for(shared.acquire(), 0.01)
        except TimeoutError:
            print("timed out")


asyncio.run(contend())
try:
    asyncio.run(contend())
except RuntimeError as error:
    print("RuntimeError", str(error).endswith("is bound to a different event loop"))
else:
    print("no error")

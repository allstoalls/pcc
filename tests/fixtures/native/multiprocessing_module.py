"""The public names of multiprocessing, with processes of every start method."""
import ctypes
import multiprocessing as mp
import multiprocessing.connection as connection
import multiprocessing.dummy
import multiprocessing.managers as managers
import multiprocessing.shared_memory as shared_memory
import os
import re
import signal
import sys
import time
from concurrent.futures import ProcessPoolExecutor


def show(*values):
    """Print without process numbers, addresses and the names of memory."""
    text = " ".join(str(value) for value in values)
    print(re.sub(r"parent=\d+|0x[0-9a-f]+|psm_[0-9a-f]+", "...", text), flush=True)


def error(call, *args, **kwargs):
    try:
        show("value", call(*args, **kwargs))
    except BaseException as caught:
        show(type(caught).__module__, type(caught).__name__, caught)


def put(queue, value):
    queue.put((value, mp.current_process().name, mp.current_process().daemon, mp.parent_process().name))


def leave(code):
    sys.exit(code)


def wrong():
    raise ValueError("wrong")


def wait_long():
    time.sleep(60)


def echo(pipe, other):
    other.close()  # A forked child has the parent's end too.
    while True:
        try:
            message = pipe.recv()
        except EOFError:
            break
        pipe.send(message * 2)
    pipe.close()


def add(lock, count, numbers, times):
    for _ in range(times):
        with lock:
            count.value += 1
            numbers[1] += 2


def meet(barrier, event, condition, semaphore, queue):
    barrier.wait(30)
    event.wait(30)
    with semaphore:
        with condition:
            condition.notify_all()
    queue.put("met")


def work(queue, done):
    while True:
        item = queue.get()
        if item is None:
            queue.task_done()
            break
        done.put(item * item)
        queue.task_done()


def square(number):
    return number * number


def product(first, second):
    if second == 0:
        raise ZeroDivisionError("second is 0")
    return first * second


def prepare(value):
    global prepared
    prepared = value


def with_prepared(number):
    return prepared + number


def share(name, listed):
    memory = shared_memory.SharedMemory(name=name)
    memory.buf[0:5] = b"child"
    memory.close()
    listed[1] = 70
    listed.shm.close()


def change(table, items, space):
    table["child"] = [1, 2]
    items.append(4)
    space.name = "changed"


def call_server(address, key):
    with connection.Client(address, authkey=key) as client:
        client.send({"one": 1})
        client.send_bytes(b"some bytes")
        sys.exit(0 if client.recv() == "reply" else 1)


class Point(ctypes.Structure):
    _fields_ = [("x", ctypes.c_int), ("y", ctypes.c_double)]


class Counter:
    def __init__(self, start):
        self.count = start

    def next(self):
        self.count += 1
        return self.count


class CounterManager(managers.BaseManager):
    pass


CounterManager.register("Counter", Counter)


def processes(context):
    queue = context.Queue()
    process = context.Process(target=put, args=(queue,), kwargs={"value": 1}, name="first", daemon=True)
    show(process.name, process.daemon, process.exitcode, process.pid, process.is_alive(), process)
    error(process.join)
    process.start()
    show(queue.get(timeout=60), process.ident == process.pid)
    process.join()
    show(process.exitcode, process.is_alive(), connection.wait([process.sentinel], 0) == [process.sentinel])
    error(process.start)
    process.close()
    error(process.is_alive)
    queue.close()
    queue.join_thread()
    for target, args in ((leave, (3,)), (leave, (0,))):
        process = context.Process(target=target, args=args)
        process.start()
        process.join(60)
        show(process.exitcode)
    process = context.Process(target=wait_long)
    process.start()
    show(process in mp.active_children())
    process.terminate()
    process.join()
    show(process.exitcode == -signal.SIGTERM, process in mp.active_children())
    process = context.Process(target=wait_long)
    process.start()
    process.kill()
    process.join()
    show(process.exitcode)


def pipes(context):
    here, there = context.Pipe()
    process = context.Process(target=echo, args=(there, here))
    process.start()
    there.close()
    here.send([1, "two"])
    show(here.poll(60), here.recv())
    here.send(b"x" * 100000)
    show(len(here.recv()))
    here.close()
    process.join()
    show(process.exitcode, here.closed)
    reader, writer = context.Pipe(duplex=False)
    show(reader.readable, reader.writable, writer.readable, writer.writable, reader.poll())
    error(reader.send, 1)
    error(writer.recv)
    writer.send_bytes(b"0123456789", 2, 5)
    show(reader.recv_bytes())
    error(writer.send_bytes, b"abc", 4)
    error(writer.send_bytes, b"abc", 1, 5)
    writer.send_bytes(b"0123456789")
    error(reader.recv_bytes, 5)
    buffer = bytearray(20)
    writer = None
    reader.close()
    reader, writer = context.Pipe(duplex=False)
    writer.send_bytes(b"into")
    show(reader.recv_bytes_into(buffer, 3), bytes(buffer))
    writer.close()
    error(reader.recv)
    error(writer.send, 1)


def locks(context):
    lock, count, numbers = context.Lock(), context.Value("i", 5), context.Array("d", [1.5, 2.5, 3.5])
    workers = [context.Process(target=add, args=(lock, count, numbers, 50)) for _ in range(2)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    show(count.value, numbers[:], len(numbers), lock)
    show(lock.acquire(), lock.acquire(block=False), lock.acquire(timeout=0.01), lock.release())
    error(lock.release)
    again = context.RLock()
    show(again.acquire(), again.acquire(), again.release(), again.release())
    error(again.release)
    show(context.BoundedSemaphore(2), context.Semaphore(3))
    bounded = context.BoundedSemaphore(1)
    error(bounded.release)
    barrier, event, condition = context.Barrier(2), context.Event(), context.Condition()
    semaphore, queue = context.Semaphore(1), context.Queue()
    process = context.Process(target=meet, args=(barrier, event, condition, semaphore, queue))
    process.start()
    barrier.wait(60)
    show(event.is_set())
    with condition:
        event.set()
        show(condition.wait(60), condition.wait_for(lambda: True))
    show(queue.get(timeout=60), event.is_set(), event)
    process.join()


def queues(context):
    tasks, done = context.JoinableQueue(), context.Queue(3)
    process = context.Process(target=work, args=(tasks, done))
    process.start()
    for number in (3, 4, None):
        tasks.put(number)
    tasks.join()
    show(done.get(), done.get())
    process.join()
    error(tasks.task_done)
    error(done.get, False)
    error(done.get, timeout=0.01)
    for number in range(3):
        done.put(number)
    error(done.put_nowait, 1)
    show([done.get() for _ in range(3)])
    done.close()
    error(done.put, 1)


def pools(context):
    with context.Pool(2, initializer=prepare, initargs=(100,)) as pool:
        show(pool.map(square, range(10)), pool.map(with_prepared, [1, 2], chunksize=1))
        show(list(pool.imap(square, [3, 2, 1])), sorted(pool.imap_unordered(square, [3, 2, 1])))
        show(pool.apply(product, (3, 4)), pool.starmap(product, [(1, 2), (3, 4)]))
        got = []
        result = pool.apply_async(product, (5,), {"second": 6}, callback=lambda value: got.append(value))
        show(result.get(60), result.ready(), result.successful())
        failed = pool.map_async(square, ["a"], error_callback=lambda e: got.append(type(e).__name__))
        failed.wait(60)
        error(failed.get)
        error(pool.apply, product, (1, 0))
        show(got)
        pool.close()
        error(pool.map, square, [1])
        pool.join()
    error(context.Pool, 0)


def shared(context):
    memory = shared_memory.SharedMemory(create=True, size=10)
    listed = shared_memory.ShareableList([1, 2, "text", None, 2.5, b"by", True])
    process = context.Process(target=share, args=(memory.name, listed))
    process.start()
    process.join()
    show(bytes(memory.buf[:6]), memory.size >= 10, listed, len(listed), listed.format)
    show(listed.index("text"), listed.count(70))
    error(listed.index, "none")
    error(listed.__setitem__, 2, "much longer than before")
    memory.close()
    memory.unlink()
    error(shared_memory.SharedMemory, memory.name)
    listed.shm.close()
    listed.shm.unlink()
    error(shared_memory.SharedMemory, create=True, size=0)
    point = context.Value(Point, 3, 4.5, lock=False)
    points = context.Array(Point, [(1, 2.0), (3, 4.0)])
    show(point.x, point.y, [(p.x, p.y) for p in points], context.RawArray("h", 3)[:], context.RawValue("c", b"a").value)


def managed(context):
    with context.Manager() as manager:
        table, items, space = manager.dict(a=1), manager.list([1, 2, 3]), manager.Namespace(name="first")
        process = context.Process(target=change, args=(table, items, space))
        process.start()
        process.join()
        show(sorted(table.items()), items, items[1:], space.name, len(table), "a" in table)
        error(table.__getitem__, "none")
        value, array = manager.Value("i", 3), manager.Array("i", [1, 2])
        value.value += 4
        show(value.value, array[1], manager.Queue(2).empty())
        lock = manager.Lock()
        show(lock.acquire(), lock.acquire(False), lock.release())
        nested = manager.list([manager.dict(x=1)])
        nested[0]["x"] = 5
        show(nested[0].copy(), str(table), table._getvalue())
    counters = CounterManager(ctx=context)
    counters.start()
    counter = counters.Counter(5)
    show(counter.next(), counter.next())
    error(getattr, counter, "count")
    counters.shutdown()


def listening(context):
    for family in ("AF_UNIX", "AF_INET"):
        with connection.Listener(family=family, authkey=b"key") as listener:
            process = context.Process(target=call_server, args=(listener.address, b"key"))
            process.start()
            with listener.accept() as accepted:
                show(accepted.recv(), accepted.recv_bytes(), listener.last_accepted is not None)
                accepted.send("reply")
            process.join()
            show(process.exitcode)


def rest():
    show(mp.cpu_count() == os.cpu_count(), mp.current_process(), mp.parent_process(), mp.active_children())
    error(mp.get_context, "none")
    error(mp.set_start_method, "none")
    show(mp.get_start_method(allow_none=True) is not None, mp.freeze_support())
    error(mp.set_start_method, "fork")
    with multiprocessing.dummy.Pool(3) as pool:
        show(pool.map(square, range(5)))
    show(mp.TimeoutError.__mro__[1].__name__, issubclass(mp.BufferTooShort, mp.ProcessError))
    show(mp.get_logger().name, mp.reducer.__name__, mp.allow_connection_pickling())
    with ProcessPoolExecutor(2) as executor:
        show(list(executor.map(square, range(4))), executor.submit(product, 2, 3).result())
        show(type(executor.submit(wrong).exception()).__name__)


if __name__ == "__main__":
    # A helper process that runs this part again would start others.
    if os.environ.get("STARTED"):
        sys.exit("the program started again instead of a helper process")
    os.environ["STARTED"] = "1"
    chosen = sys.argv[1:2] or ["spawn", "fork", "forkserver"]
    parts = (processes, pipes, locks, queues, pools, shared, managed, listening)
    if sys.argv[2:]:
        parts = [part for part in parts if part.__name__ in sys.argv[2:]]
    for method in chosen:
        for part in parts if method == chosen[0] else parts[:2]:
            show("--", method, part.__name__)
            part(mp.get_context(method))
    rest()

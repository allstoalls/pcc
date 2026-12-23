"""ThreadPoolExecutor and its futures, with calls that must run at the same time."""
import concurrent.futures
import threading
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed, wait


def show(label, action):
    try:
        print(label, action())
    except Exception as error:
        print(label, type(error).__name__, error)


def together(workers):
    """Every task waits for the others, so they must run at the same time."""
    lock = threading.Lock()
    everyone = threading.Event()
    arrived = []

    def task(index):
        with lock:
            arrived.append(index)
            if len(arrived) == workers:
                everyone.set()
        return index * index if everyone.wait(10) else "alone"

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(task, index) for index in range(workers)]
        return [future.result() for future in futures]


show("together", lambda: together(8))


def failing():
    with ThreadPoolExecutor(2) as pool:
        future = pool.submit(int, "x")
        error = future.exception()
        return type(error).__name__, str(error), future.done(), future.running(), future.cancelled()


show("failing", failing)


def raised():
    with ThreadPoolExecutor(2) as pool:
        return pool.submit(int, "y").result()


show("raised", raised)
show("map", lambda: list(ThreadPoolExecutor(3).map(pow, [1, 2, 3], [2, 2, 2])))


def finished():
    with ThreadPoolExecutor(3) as pool:
        futures = {pool.submit(len, "a" * size): size for size in range(5)}
        return sorted((futures[future], future.result()) for future in as_completed(futures))


show("finished", finished)


def waiting():
    release = threading.Event()
    with ThreadPoolExecutor(2) as pool:
        quick = pool.submit(int, "1")
        slow = pool.submit(release.wait, 10)
        done, rest = wait([quick, slow], return_when=concurrent.futures.FIRST_COMPLETED)
        answer = (quick in done, slow in rest)
        try:
            slow.result(timeout=0.01)
        except concurrent.futures.TimeoutError:
            answer += ("timeout",)
        release.set()
    return answer, slow.result()


show("waiting", waiting)


def cancelling():
    release = threading.Event()
    pool = ThreadPoolExecutor(1)
    first = pool.submit(release.wait, 10)
    second = pool.submit(int, "2")
    seen = []
    second.add_done_callback(lambda future: seen.append(future.cancelled()))
    answer = (second.cancel(), second.cancelled(), second.done(), seen)
    release.set()
    pool.shutdown()
    try:
        second.result()
    except concurrent.futures.CancelledError as error:
        answer += (type(error).__name__,)
    return answer + (first.result(), first.cancel())


show("cancelling", cancelling)


def after_shutdown():
    pool = ThreadPoolExecutor(1)
    pool.shutdown()
    return pool.submit(int)


show("shutdown", after_shutdown)
show("workers", lambda: ThreadPoolExecutor(0))


def callbacks():
    seen = []
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(int, "3")
        wait([future])
        future.add_done_callback(lambda done: seen.append(done.result()))
        future.add_done_callback(lambda done: 1 / 0)
        future.add_done_callback(lambda done: seen.append("after the error"))
    return seen


logging.disable(logging.CRITICAL)
show("callbacks", callbacks)


def initialized():
    names = []
    with ThreadPoolExecutor(1, initializer=names.append, initargs=("ready",)) as pool:
        first = pool.submit(names.append, "called")
    return names, first.result()


show("initialized", initialized)


def broken():
    pool = ThreadPoolExecutor(1, initializer=int, initargs=("x",))
    future = pool.submit(int)
    kind = type(future.exception()).__name__
    pool.shutdown()
    return kind, isinstance(future.exception(), concurrent.futures.BrokenExecutor), pool.submit(int)


show("broken", broken)


def buffered():
    taken = []

    def numbers():
        for number in range(6):
            taken.append(number)
            yield number

    with ThreadPoolExecutor(2) as pool:
        results = pool.map(str, numbers(), buffersize=2)
        steps = [len(taken)]
        for result in results:
            steps.append((result, len(taken)))
    return steps


show("buffered", buffered)
show("buffer size", lambda: ThreadPoolExecutor(1).map(str, [], buffersize=0))


def map_error():
    with ThreadPoolExecutor(2) as pool:
        results = pool.map(int, ["1", "x", "3"])
        found = [next(results)]
        try:
            next(results)
        except ValueError as error:
            found.append(str(error))
        return found, list(results)


show("map error", map_error)


def unfinished():
    release = threading.Event()
    with ThreadPoolExecutor(3) as pool:
        futures = [pool.submit(release.wait, 10) for _ in range(3)]
        answers = []
        try:
            list(as_completed(futures, timeout=0.01))
        except TimeoutError as error:
            answers.append(str(error))
        try:
            list(pool.map(release.wait, [10], timeout=0.01))
        except TimeoutError as error:
            answers.append(repr(error))
        answers.append(len(wait(futures, timeout=0).not_done))
        release.set()
        answers.append(len(wait(futures).done))
    return answers


show("unfinished", unfinished)


def first_exception():
    release = threading.Event()
    with ThreadPoolExecutor(2) as pool:
        slow = pool.submit(release.wait, 10)
        bad = pool.submit(int, "z")
        done, rest = wait([slow, bad], return_when=concurrent.futures.FIRST_EXCEPTION)
        release.set()
    return bad in done, slow in rest


show("first exception", first_exception)
show("return when", lambda: wait([concurrent.futures.Future()], return_when="NEVER"))


def states():
    future = concurrent.futures.Future()
    texts = [repr(future).split(" ", 3)[3]]
    texts.append(future.set_running_or_notify_cancel())
    texts.append(repr(future).split(" ", 3)[3])
    future.set_result(1)
    texts.append(repr(future).split(" ", 3)[3])
    try:
        future.set_result(2)
    except concurrent.futures.InvalidStateError as error:
        texts.append(str(error).split(":")[0])
    return texts


show("states", states)


def shut_down_early():
    release = threading.Event()
    pool = ThreadPoolExecutor(1)
    first = pool.submit(release.wait, 10)
    while not first.running():
        pass
    rest = [pool.submit(int) for _ in range(3)]
    pool.shutdown(wait=False, cancel_futures=True)
    release.set()
    return first.result(), [future.cancelled() for future in rest]


show("shut down early", shut_down_early)


def many():
    lock = threading.Lock()
    total = [0]

    def add(number):
        with lock:
            total[0] += number
        return number

    with ThreadPoolExecutor(8) as pool:
        returned = sum(pool.map(add, range(2000)))
    return returned, total[0]


show("many", many)


def held_threads():
    """Threads read back from containers and attributes keep their methods."""
    class Holder:
        pass

    holder = Holder()
    seen = []
    holder.threads = [threading.Thread(target=seen.append, args=(index,)) for index in range(3)]
    before = [thread.is_alive() for thread in holder.threads]
    for thread in holder.threads:
        thread.start()
    for thread in holder.threads:
        thread.join(timeout=10)
    try:
        holder.threads[0].start()
    except RuntimeError as error:
        again = str(error)
    return before, sorted(seen), [thread.is_alive() for thread in holder.threads], again


show("held threads", held_threads)

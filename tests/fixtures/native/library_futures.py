# concurrent.futures: futures by hand and the thread pool.
import concurrent.futures, threading, time
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor, TimeoutError, as_completed, wait, FIRST_COMPLETED, FIRST_EXCEPTION, ALL_COMPLETED

f = Future(); print(f.done(), f.running(), f.cancelled(), repr(f).split(" at ")[0], repr(f).endswith("state=pending>"))
seen = []
f.add_done_callback(lambda done: seen.append(done.result())); print(f.set_running_or_notify_cancel(), f.running(), f.cancel())
f.set_result(5); print(f.result(), f.exception(), seen, repr(f).endswith("state=finished returned int>"))
try:
    f.set_result(6)
except concurrent.futures.InvalidStateError as error:
    print(type(error).__name__, str(error).split(":")[0])
f = Future(); print(f.cancel(), f.cancelled(), f.done(), f.set_running_or_notify_cancel())
try:
    f.result()
except CancelledError as error:
    print("cancelled", error.args)
f = Future()
try:
    f.result(timeout=0.01)
except TimeoutError:
    print("timeout")
with ThreadPoolExecutor(max_workers=3, thread_name_prefix="work", initializer=seen.append, initargs=("start",)) as pool:
    print(list(pool.map(pow, (2, 3, 4), (5, 2, 1))), pool.submit(lambda *a, **k: (a, k), 1, x=2).result())
    print(pool.submit(lambda: threading.current_thread().name).result().rsplit("_", 1)[0])
    failing = pool.submit(int, "x")
    print(type(failing.exception()).__name__, failing.done())
    try:
        list(pool.map(int, ("1", "x", "3")))
    except ValueError as error:
        print(error)
    slow = [pool.submit(time.sleep, delay) for delay in (0.3, 0.01)]
    done, pending = wait(slow, return_when=FIRST_COMPLETED); print(len(done), len(pending), slow[1] in done)
    print(sorted(future.result() is None for future in as_completed(slow, timeout=5)), wait(slow, return_when=ALL_COMPLETED).not_done)
    print(list(pool.map(str, range(7), chunksize=2)), list(pool.map(str, range(5), buffersize=2)))
    result = wait([pool.submit(int, "x"), pool.submit(time.sleep, 0.2)], return_when=FIRST_EXCEPTION); print(type(result).__name__, len(result.done) >= 1)
print("start" in seen)
try:
    pool.submit(int)
except RuntimeError as error:
    print(error)
pool = ThreadPoolExecutor(1); gate = threading.Event(); first = pool.submit(gate.wait); others = [pool.submit(int) for _ in range(3)]
while not first.running():  # shutdown cancels what no thread has taken
    time.sleep(0.001)
pool.shutdown(wait=False, cancel_futures=True); gate.set(); print(first.result(), [o.cancelled() for o in others])
for call in (lambda: ThreadPoolExecutor(0), lambda: ThreadPoolExecutor(initializer=5), lambda: pool.map(int, "1", chunksize=0), lambda: ThreadPoolExecutor(1).map(int, "1", buffersize=0)):
    try:
        call()
    except (ValueError, TypeError, RuntimeError) as error:
        print(type(error).__name__, error)


def broken():
    raise LookupError("in the initializer")


import logging; logging.disable(logging.CRITICAL)
with ThreadPoolExecutor(1, initializer=broken) as pool:
    try:
        pool.submit(int).result()
    except concurrent.futures.thread.BrokenThreadPool as error:
        print(type(error).__name__, error)
# pcc has no _interpreters, without which CPython leaves this name out too.
print(sorted(n for n in concurrent.futures.__all__ if n != "InterpreterPoolExecutor"), concurrent.futures.thread.ThreadPoolExecutor is ThreadPoolExecutor, concurrent.futures._base.Future is Future)

"""_queue.SimpleQueue: errors, timeouts and several producers and consumers."""

import queue
import threading
import time
from _queue import Empty, SimpleQueue

print(queue.SimpleQueue is SimpleQueue, queue.Empty is Empty, SimpleQueue, Empty.__mro__[1])
q = SimpleQueue()


def show(function):
    try:
        print(repr(function()))
    except Exception as error:
        print(type(error).__name__, error)


show(lambda: q.get(timeout=-1))
show(lambda: q.get(False, -1))
show(lambda: q.get(timeout="x"))
show(lambda: q.get(False, "x"))
show(lambda: q.get(timeout=float("nan")))
show(lambda: q.get(timeout=1e30))
show(lambda: q.get(timeout=0))
show(lambda: q.get(timeout=0.02))
show(lambda: q.get_nowait())
show(lambda: q.put(1, False, "x"))
show(lambda: q.put_nowait(2))
show(lambda: (q.qsize(), q.empty()))
show(lambda: q.get())
show(lambda: q.get(True, 1))
show(lambda: (q.qsize(), q.empty()))
show(lambda: SimpleQueue[int])
q.put(None)
q.put(q)
print(q.get(), q.get() is q)


def consume(source, out):
    count = total = 0
    while True:
        item = source.get()
        if item is None:
            break
        count += 1
        total += item
    out.put((count, total))


def produce(source, start):
    for number in range(start, start + 500):
        source.put(number)


source, out = SimpleQueue(), SimpleQueue()
consumers = [threading.Thread(target=consume, args=(source, out)) for _ in range(4)]
producers = [threading.Thread(target=produce, args=(source, start)) for start in range(0, 2000, 500)]
for thread in consumers + producers:
    thread.start()
for thread in producers:
    thread.join()
for _ in consumers:
    source.put(None)
for thread in consumers:
    thread.join()
results = [out.get_nowait() for _ in consumers]
print(sum(count for count, _ in results), sum(total for _, total in results), out.empty(), source.qsize())

# One producer's items arrive in order.
ordered = SimpleQueue()
feeder = threading.Thread(target=produce, args=(ordered, 0))
feeder.start()
print([ordered.get(timeout=30) for _ in range(500)] == list(range(500)))
feeder.join()

late = threading.Thread(target=lambda: (time.sleep(0.05), q.put("late")))
late.start()
print(q.get(timeout=30))
late.join()
start = time.monotonic()
show(lambda: q.get(timeout=0.05))
print(time.monotonic() - start >= 0.049)

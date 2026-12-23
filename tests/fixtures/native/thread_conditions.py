"""threading.Condition: shared locks, counted notifications, wait_for and errors."""
import queue
import threading


def start(target, *args):
    thread = threading.Thread(target=target, args=args)
    thread.start()
    return thread


def bounded_buffer(lock):
    """Two conditions over one lock, as in queue.Queue."""
    not_empty = threading.Condition(lock)
    not_full = threading.Condition(lock)
    items, taken = [], []

    def produce(base):
        for i in range(200):
            with not_full:
                while len(items) >= 3:
                    not_full.wait()
                items.append(base + i)
                not_empty.notify()

    def consume():
        for _ in range(200):
            with not_empty:
                while not items:
                    not_empty.wait()
                taken.append(items.pop(0))
                not_full.notify()

    threads = [start(produce, n * 1000) for n in range(3)] + [start(consume) for _ in range(3)]
    for thread in threads:
        thread.join()
    print(len(taken), sum(taken), sorted(taken) == sorted(n * 1000 + i for n in range(3) for i in range(200)))


bounded_buffer(threading.Lock())
bounded_buffer(threading.RLock())

lock = threading.Lock()
shared = threading.Condition(lock)
with lock:
    print("locked through the lock", shared.locked(), shared.acquire(False), shared.acquire(blocking=False))
with shared:
    print("locked through the condition", lock.locked(), lock.acquire(False))
print(lock.locked(), shared.locked(), shared.acquire(timeout=0.5), lock.locked(), shared.release())


def counted(condition):
    ready, woken = [], []

    def wait(n):
        with condition:
            ready.append(n)
            condition.wait()
            woken.append(n)

    threads = [start(wait, n) for n in range(6)]

    def count_after(action, expected):
        while True:
            with condition:
                if len(ready) == 6:
                    break
        with condition:
            action()
        while True:
            with condition:
                if len(woken) >= expected:
                    return len(woken)

    print(count_after(lambda: condition.notify(0), 0), count_after(lambda: condition.notify(2), 2),
          count_after(condition.notify, 3), count_after(lambda: condition.notify(n=1), 4),
          count_after(condition.notify_all, 6))
    for thread in threads:
        thread.join()


counted(threading.Condition())
counted(threading.Condition(threading.Lock()))

# The default lock is an RLock: wait gives up every level and restores them.
nested = threading.Condition()
state = []


def answer():
    with nested:
        state.append("answered")
        nested.notify()


with nested:
    with nested:
        helper = start(answer)
        print(nested.wait_for(lambda: list(state)), nested.locked())
    print("still held", nested.locked())
print("released", nested.locked())
helper.join()

with nested:
    print(nested.wait(0), nested.wait(0.01), nested.wait(-1), nested.wait(timeout=0.01))
    print(nested.wait_for(lambda: 0, 0.02), nested.wait_for(lambda: "", timeout=0),
          nested.wait_for(predicate=lambda: "value"))

for call in (nested.wait, nested.notify, nested.notify_all, nested.release, shared.wait, shared.notify,
             shared.release, lambda: nested.wait_for(lambda: False)):
    try:
        call()
    except RuntimeError as error:
        print("RuntimeError", error)
with nested:
    for call in (lambda: nested.wait("soon"), lambda: nested.wait_for(lambda: 1 / 0), lambda: nested.wait_for(),
                 lambda: nested.notify(1, 2)):
        try:
            call()
        except (TypeError, ZeroDivisionError) as error:
            print(type(error).__name__)
print("free again", nested.locked())


def through_queue(kind):
    q = kind(maxsize=2)
    seen = []

    def work():
        while (item := q.get()) is not None:
            seen.append(item)
            q.task_done()
        q.task_done()

    threads = [start(work) for _ in range(3)]
    for i in range(300):
        q.put(i)
    q.join()
    print(kind.__name__, len(seen), sum(seen), q.empty())
    for _ in threads:
        q.put(None)
    for thread in threads:
        thread.join()
    try:
        q.get(timeout=0.01)
    except queue.Empty:
        print("empty")


through_queue(queue.Queue)
through_queue(queue.LifoQueue)

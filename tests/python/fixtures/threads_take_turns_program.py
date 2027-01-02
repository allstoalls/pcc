"""Threads that compute, sleep, wait for one another, use files, start threads and collect, all at once."""
import gc
import os
import queue
import tempfile
import threading
import time


class Node:
    def __init__(self, n, following=None):
        self.n = n
        self.following = following
        self.items = [n, str(n)]
        self.names = {n: self.items}


class Counted:
    log = []

    def __init__(self, n):
        self.n = n

    def __del__(self):
        Counted.log.append(self.n)


def work(k, rounds):
    total, kept = 0, []
    for i in range(rounds):
        first = Node(i, Node(i + 1))
        second = Node(k, first)
        first.following.following = second if i % 7 == 0 else None
        kept.append(second)
        total += len(second.items) + second.following.n + len(first.names)
        if len(kept) > 50:
            kept = kept[25:]
    return total


shared, order, turn = {}, [], [0]
lock, changed = threading.Lock(), threading.Condition()


def computing(k):
    for _ in range(4):
        value = work(k, 2000)
        with lock:
            shared[k] = shared.get(k, 0) + value


def sleeping(k):
    for _ in range(40):
        time.sleep(0.0005)
        value = work(k, 20)
        with lock:
            shared[k] = shared.get(k, 0) + value


def in_order(k, count):
    for _ in range(100):
        with changed:
            while turn[0] % count != k:
                changed.wait()
            order.append(k)
            turn[0] += 1
            changed.notify_all()


def files(k, folder):
    for r in range(40):
        name = os.path.join(folder, f"{k}.{r % 3}")
        with open(name, "w") as out:
            out.write("x" * (r + k))
        with open(name) as source:
            assert len(source.read()) == r + k
    shared[k] = r


def producer(items, count):
    for i in range(count):
        items.put(Counted(i))
    items.put(None)


def consumer(items, out):
    while (item := items.get()) is not None:
        out.append(item.n)


def starts():
    box = []
    for i in range(40):
        thread = threading.Thread(target=box.append, args=(i,))
        thread.start()
        if i % 2:
            thread.join()
        else:
            work(1, 30)
    while len(box) < 40:
        time.sleep(0.001)
    shared["starts"] = sum(box)


def collecting():
    for _ in range(12):
        gc.collect()
        work(3, 50)
    shared["collected"] = True


def appends(out, k):
    for i in range(4000):
        out.append((k, i))


def once():
    items, out, many = queue.Queue(maxsize=3), [], []
    turn[0] = 0
    order.clear()
    shared.clear()
    Counted.log.clear()
    with tempfile.TemporaryDirectory() as folder:
        threads = [threading.Thread(target=target, args=args) for target, args in (
            *((computing, (k,)) for k in (100, 101)),
            *((sleeping, (k,)) for k in (200, 201, 202)),
            *((in_order, (k, 3)) for k in range(3)),
            *((files, (k, folder)) for k in (1, 2)),
            (producer, (items, 400)), (consumer, (items, out)), (starts, ()), (collecting, ()),
            *((appends, (many, k)) for k in range(3)),
        )]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    gc.collect()
    print(sorted((str(k), v) for k, v in shared.items()))
    print(out == list(range(400)), order == [0, 1, 2] * 100, sorted(Counted.log) == list(range(400)))
    print([[i for k, i in many if k == j] == list(range(4000)) for j in range(3)], threading.active_count())


for _ in range(3):
    once()

"""select, poll, kqueue and epoll on pipes."""
import os
import select
import signal
import threading
import time


def attempt(call, *arguments, **options):
    try:
        result = call(*arguments, **options)
    except Exception as error:
        result = type(error).__name__, str(error)
    return result


class Named:
    def __init__(self, result):
        self.result = result

    def fileno(self):
        return self.result


class End:
    """One end of a pipe, as an object with fileno()."""

    def __init__(self, descriptor):
        self.descriptor = descriptor

    def fileno(self):
        return self.descriptor

    def send(self, data):
        return os.write(self.descriptor, data)

    def recv(self, size):
        return os.read(self.descriptor, size)


class Real:
    def __float__(self):
        return 0.0


def places(lists, *names):
    """The names of the objects that select() returned."""
    return [[next(name for name, value in names if value is item) for item in items] for items in lists]


reader, writer = os.pipe()
left, right = map(End, os.pipe())
names = ("reader", reader), ("writer", writer), ("left", left), ("right", right)
print(places(select.select([reader, left], [writer, right], [reader], 0), *names))
os.write(writer, b"x")
right.send(b"y")
print(places(select.select([reader, left], [], [], 5), *names), places(select.select([left, left], (), ()), *names))
start = time.monotonic()
left.recv(1)
print(select.select([left], [], [], 0.05), 0.04 < time.monotonic() - start < 5)
print(select.select([], [], [], 0), select.select((), {}, "", 0.0))
print(attempt(select.select)[0], attempt(select.select, [], [])[0], attempt(select.select, [], [], [], 0, 0)[0])
for arguments in (
        (1, [], []), ([], [], [], -1), ([], [], [], "1"), ([], [], [], float("nan")),
        ([], [], [], 1e300), (["a"], [], []), ([None], [], []), ([Named("a")], [], []), ([-1], [], []),
        ([1024], [], [], 0), ([2 ** 40], [], []), ([Named(-1)], [], []), ([Named(None)], [], []), ([], [], [], Real())):
    print(attempt(select.select, *arguments))
right.send(b"z")
print(places(select.select(iter([left]), [], [], 0), *names), select.error is OSError, select.PIPE_BUF)
closed = os.dup(reader)
os.close(closed)
print(attempt(select.select, [closed], [], [], 0))

if hasattr(select, "poll"):
    watch = select.poll()
    print(type(watch).__name__, attempt(type(watch)))
    print(watch.register(reader, select.POLLIN), watch.register(left), watch.register(writer, select.POLLIN))
    print([("reader" if found == reader else "left", happened) for found, happened in watch.poll()])
    print(watch.modify(left, select.POLLIN), watch.poll(1000) == [(reader, 1), (left.fileno(), 1)])
    print(watch.unregister(left), attempt(watch.unregister, left)[0], attempt(watch.modify, left, 1))
    print(watch.unregister(reader), watch.poll(10), watch.poll(0.0))
    print(attempt(watch.register)[0], attempt(watch.register, reader, 1, 1)[0])
    for arguments in (("a",), (-1,), (reader, -1), (reader, 65536), (reader, "a"), (2 ** 40,)):
        print(attempt(watch.register, *arguments))
    for argument in ("a", 2 ** 70, 1e300, float("nan")):
        print(attempt(watch.poll, argument))
    ready = select.poll()
    ready.register(writer, select.POLLOUT)
    for argument in (2 ** 31, 2 ** 40):  # an error only where the platform has no ppoll
        print(attempt(ready.poll, argument) == attempt(ready.poll) or attempt(ready.poll, argument))
    missing = select.poll()
    missing.register(closed)
    print(missing.poll(0) == [(closed, select.POLLNVAL)])

left.recv(1)
# A signal's handler runs and the wait goes on with the time that is left.
seen = []
signal.signal(signal.SIGALRM, lambda number, frame: seen.append(number))
signal.alarm(1)
start = time.monotonic()
print(select.select([left], [], [], 1.3), 1.29 < time.monotonic() - start < 10, seen == [signal.SIGALRM])


def interrupt(number, frame):
    raise ValueError("from the handler")


signal.signal(signal.SIGALRM, interrupt)
signal.alarm(1)
print(attempt(select.select, [left], [], []))
threading.Timer(0.05, right.send, (b"later",)).start()
print(places(select.select([left], [], []), *names), left.recv(10))

if hasattr(select, "kqueue"):
    queue = select.kqueue()
    event = select.kevent(reader)
    print(event == select.kevent(reader), event != select.kevent(writer), event < select.kevent(reader + 1),
          attempt(hash, event)[0], attempt(lambda: event < 3)[0])
    print(select.kevent(1, 2, 3, 4, 5, 6), select.kevent(1, data=-1))
    print(queue.control([event], 0), queue.control(None, 5, 5) == [
        select.kevent(reader, select.KQ_FILTER_READ, select.KQ_EV_ADD, 0, 1, 0)])
    event.flags = select.KQ_EV_DELETE
    print(queue.control([event], 1, 0), queue.closed, queue.fileno() > 2)
    print(attempt(queue.control, [event], 0))
    timer = select.kevent(7, select.KQ_FILTER_TIMER, select.KQ_EV_ADD | select.KQ_EV_ONESHOT, data=10, udata=9)
    print([(found.ident, found.filter, found.data, found.udata) for found in queue.control([timer], 3)])
    print(attempt(queue.control)[0], attempt(select.kevent)[0])
    for arguments in (([1], 0), (1, 0), (None, -1), (None, 1, -1), (None, 1, "a"), (None, "a")):
        print(attempt(queue.control, *arguments))
    for arguments in (("a",), (-1,), (2 ** 64,), (1, 2 ** 15), (1, 1, "a"), (1, 1, 1, 1, 2 ** 63)):
        print(attempt(select.kevent, *arguments))
    print(queue.close(), queue.close(), queue.closed, attempt(queue.fileno), attempt(queue.control, None, 0))

if hasattr(select, "epoll"):
    with select.epoll() as queue:
        print(queue.register(reader, select.EPOLLIN), queue.poll() == [(reader, select.EPOLLIN)])
        print(queue.modify(reader, select.EPOLLOUT), queue.poll(0.01), queue.poll(timeout=0, maxevents=1))
        print(queue.unregister(reader), attempt(queue.unregister, reader), attempt(queue.modify, reader, 1))
        print(queue.register(left), attempt(queue.register, left), queue.fileno() > 2, queue.closed)
        print(attempt(queue.register)[0])
        for arguments in (("a",), (-1, 1), (reader, "a")):
            print(attempt(queue.register, *arguments))
        for options in ({"timeout": "a"}, {"maxevents": 0}, {"maxevents": -2}, {"timeout": 1e300}):
            print(attempt(queue.poll, **options))
    print(queue.closed, attempt(queue.fileno), attempt(queue.poll), attempt(queue.register, 1), queue.close())
    print(attempt(select.epoll, -2), attempt(select.epoll, 1, 5), attempt(select.epoll, "a"))

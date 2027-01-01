"""A method may wait for another thread: a generator that runs one which
waits as well, a constructor, a property or an operator.

https://docs.python.org/3.15/reference/expressions.html#yield-expressions
https://docs.python.org/3.15/library/queue.html#queue.Queue.get
"""
import pytest

from tests.python.program_comparison import assert_same_as_cpython

GENERATORS = '''\
import queue
import threading


class Sub:
    def __init__(self):
        self.queue = queue.Queue()


class Stream:
    def __init__(self):
        self.subs = {}
        self.opened = threading.Event()
        self.opened.set()

    def register(self, key):
        return self.subs.setdefault(key, Sub())

    def events(self, key):
        sub = self.register(key)
        try:
            while True:
                item = sub.queue.get()
                if item is None:
                    return
                yield item
        finally:
            self.subs.pop(key)

    def both(self, key):
        decoders = {"a": str, "b": repr}
        self.opened.wait()
        for event in self.events(key):
            decoder = decoders.get(event[0])
            if decoder is not None:
                yield event[0], decoder(event[1:])


s = Stream()
sub = s.register("k")


def feed():
    for text in ("a1", "b2", "c3"):
        sub.queue.put(text)
    sub.queue.put(None)


t = threading.Thread(target=feed)
t.start()
print(list(s.both("k")), s.subs)
t.join()
'''

IMPLICIT = '''\
import threading
import queue


def wait_for(event):
    event.wait()
    return "ready"


class Started:
    def __init__(self, event):
        self.state = wait_for(event)
        self.queue = queue.Queue()

    def __enter__(self):
        self.queue.put(5)
        self.first = self.queue.get()
        return self

    def __exit__(self, *args):
        self.queue.put(6)
        self.last = self.queue.get()

    @property
    def value(self):
        self.queue.put(7)
        return self.queue.get()

    def __len__(self):
        self.queue.put(8)
        return self.queue.get()

    def __iter__(self):
        for i in range(2):
            self.queue.put(i)
            yield self.queue.get()


event = threading.Event()
threading.Timer(0.05, event.set).start()
with Started(event) as s:
    print(s.state, s.first, s.value, len(s), list(s))
print(s.last)


class Child(Started):
    def __init__(self, event):
        super().__init__(event)
        self.more = wait_for(event)


print(Child(event).more, Child(event).value)
'''


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
@pytest.mark.parametrize("program,line", ((GENERATORS, "[('a', '1'), ('b', \"'2'\")] {}"), (IMPLICIT, "ready 7")),
                         ids=("generators", "implicit-calls"))
def test_a_method_waits_as_in_cpython(tmp_path, python_program_compiler, pcc_runtime_archive, program, line):
    printed = assert_same_as_cpython(tmp_path, {"main.py": program}, python_program_compiler, pcc_runtime_archive)
    assert printed.splitlines()[-1] == line

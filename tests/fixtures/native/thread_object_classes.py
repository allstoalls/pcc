import _thread
import threading
from threading import Condition, Event, Lock, RLock, Semaphore, BoundedSemaphore


def shape(value):
    text = repr(value)
    return text[:text.index(" at 0x")] if " at 0x" in text else text


for made, cls in ((Lock(), threading.Lock), (Event(), Event), (Condition(), threading.Condition),
                  (Semaphore(3), Semaphore), (BoundedSemaphore(2), threading.BoundedSemaphore),
                  (RLock(), _thread.RLock)):
    print(type(made), type(made) is cls, isinstance(made, cls), type(made).__mro__)
print(isinstance(BoundedSemaphore(), Semaphore), isinstance(Semaphore(), BoundedSemaphore), issubclass(BoundedSemaphore, Semaphore))
print(threading.Lock is _thread.lock is _thread.LockType, type(threading.RLock).__name__, _thread.allocate_lock.__name__)
print(isinstance(Lock(), Event), isinstance(3, threading.Lock), isinstance(Event(), object))

lock = Lock()
print(shape(lock), lock.acquire(), shape(lock), lock.acquire(False), lock.locked(), lock.release(), lock.locked())
print(lock.acquire_lock(), lock.locked_lock(), lock.release_lock(), lock.locked())
rlock = RLock()
with rlock, rlock:
    print(shape(rlock).replace(str(threading.get_ident()), "ME"), rlock._is_owned(), rlock._recursion_count(), rlock.locked())
    state = rlock._release_save()
    print(state[0], rlock._is_owned(), rlock._recursion_count())
    rlock._acquire_restore(state)
print(shape(rlock))
event = Event()
print(shape(event), event.is_set(), event.set(), shape(event), event.wait(0))
condition = Condition(Lock())
print(shape(condition)[:40], condition._is_owned())
print(shape(Semaphore(4)), shape(BoundedSemaphore(5)))

for action in (lambda: Lock().release(), lambda: RLock().release(), lambda: Lock().missing,
               lambda: Semaphore(-1), lambda: type("L", (_thread.lock,), {}), lambda: _thread.lock(1)):
    try:
        print(action())
    except Exception as error:
        print(type(error).__name__, error)


class Counted(threading.Event):
    def __init__(self):
        super().__init__()
        self.sets = 0

    def set(self):
        self.sets += 1
        super().set()


class Named(Semaphore):
    label = "named"

    def acquire(self, blocking=True, timeout=None):
        print("acquire", self.label, blocking, timeout)
        return super().acquire(blocking, timeout)


class Reentrant(_thread.RLock):
    pass


counted = Counted()
worker = threading.Thread(target=counted.set)
worker.start()
print(counted.wait(5), counted.sets, isinstance(counted, Event), type(counted).__mro__)
worker.join()
with Named(1) as taken:
    print(taken)
mine = Reentrant()
with mine:
    with mine:
        print(shape(mine).replace(str(threading.get_ident()), "ME"), mine._recursion_count())
print(mine.locked(), isinstance(mine, _thread.RLock))


def through_values():
    seen = []
    for factory in (threading.Event, threading.Semaphore, threading.Condition, threading.Lock, threading.RLock):
        value = factory()
        seen.append(type(value).__name__)
    ready = getattr(threading, "Condition")(rlock)
    items = []

    def produce():
        with ready:
            items.append(1)
            ready.notify_all()

    thread = threading.Thread(target=produce)
    with ready:
        thread.start()
        while not items:
            ready.wait(5)
    thread.join()
    return seen, items


print(through_values())
print(threading.current_thread().native_id == threading.get_native_id(), threading.get_native_id() > 0)
numbers = []
worker = threading.Thread(target=lambda: numbers.append(threading.get_native_id()), name="shown")
print(worker.native_id)
worker.start()
worker.join()
print(worker.native_id == numbers[0], worker.native_id != threading.get_native_id())
try:
    _thread.set_name(3)
except TypeError as error:
    print(error)


class Other:
    """A lock of the program's own."""

    def __init__(self):
        self.held = Lock()

    def acquire(self, *args):
        return self.held.acquire(*args)

    def release(self):
        self.held.release()

    def locked(self):
        return self.held.locked()

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *details):
        self.release()


over = Condition(Other())
print(type(over).__name__, over.acquire(), over._is_owned(), over.wait(0.01), over.release())


class Signal(Event):
    def __init__(self, name):
        super().__init__()
        self.name = name

    def set(self):
        print("set", self.name)
        super().set()


class Gate(threading.Condition):
    entered = 0

    def __enter__(self):
        Gate.entered += 1
        return super().__enter__()


class Limit(Semaphore):
    pass


signal = Signal("go")
signal.set()
print(signal.is_set(), signal.wait(0), isinstance(signal, Event), type(signal).__name__)
gate = Gate()
with gate:
    gate.notify_all()
print(Gate.entered, gate._is_owned())
limit = Limit(2)
print(limit.acquire(), limit.acquire(), limit.acquire(blocking=False), limit.release(), isinstance(limit, Semaphore))


class Flag(threading.Event):
    def set(self):
        print("flag set")
        super().set()

    def wait(self, timeout=None):
        print("flag wait", timeout)
        return super().wait(timeout)


class Slots(threading.Semaphore):
    def acquire(self, blocking=True, timeout=None):
        print("slots acquire", blocking, timeout)
        return super().acquire(blocking, timeout)


# The annotation is no promise about the object: an instance of a subclass
# runs its own methods.
def drive(event: threading.Event, slots: threading.Semaphore, gate: threading.Condition, lock: threading.Lock):
    event.set()
    print(event.is_set(), event.wait(), event.wait(1), event.clear(), event.is_set(), event.wait(0))
    print(slots.acquire(), slots.acquire(False), slots.release(), slots.acquire(True, 1), slots.release())
    print(gate.__enter__(), gate.notify(), gate.notify_all(), gate.wait(0.001), gate.__exit__(None, None, None))
    with gate:
        print(gate.acquire(False), gate.release())
    print(lock.__enter__(), lock.acquire(False), lock.locked(), lock.__exit__(None, None, None), lock.locked())


drive(Flag(), Slots(), Gate(), Reentrant())
drive(threading.Event(), threading.Semaphore(), threading.Condition(), threading.Lock())
try:
    drive(3, None, None, None)
except AttributeError as error:
    print(error)


class Named(_thread.RLock):
    def __init__(self, name):
        self.name = name


print(Named("n").name, Named("n").acquire())
for make in (lambda: _thread.lock(1), lambda: _thread.lock(a=1), lambda: _thread.RLock(1), lambda: Reentrant(1)):
    try:
        make()
    except TypeError as error:
        print(error)

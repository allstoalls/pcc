"""What a lock, event, condition or semaphore takes from its class."""
import threading


def show(action):
    try:
        print(action())
    except Exception as error:
        print(type(error).__name__, error)


def kind(value):
    return repr(value).split(" at ")[0]


event, condition, slots = threading.Event(), threading.Condition(), threading.Semaphore(3)
show(lambda: kind(event))
event.set()
show(lambda: repr(event).split(": ")[1])
show(lambda: kind(condition))
show(lambda: repr(slots).split(": ")[1])
show(lambda: threading.Event()._at_fork_reinit())
show(lambda: event._at_fork_reinit())
condition.acquire()
show(lambda: condition._is_owned())
show(lambda: condition._at_fork_reinit())
show(lambda: condition._is_owned())
show(lambda: condition.acquire(False))
show(lambda: getattr(event, "_at_fork_reinit")())
show(lambda: event.missing)
show(lambda: threading.Lock()._at_fork_reinit())

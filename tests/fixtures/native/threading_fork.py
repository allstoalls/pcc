"""What threading does in a forked child."""
import os
import sys
import threading


def in_child(check):
    sys.stdout.flush()
    pid = os.fork()
    if pid == 0:
        code = 1
        try:
            check()
            sys.stdout.flush()
            code = 0
        finally:
            os._exit(code)
    print(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]))


def main_is_current():
    current = threading.current_thread()
    print(current is threading.main_thread(), current.name, current.daemon, threading.active_count())
    print(current.native_id == threading.get_native_id(), current.ident == threading.get_ident())
    print(threading._HAVE_THREAD_NATIVE_ID, finished.is_alive(), finished.join())


def objects_are_free():
    for make in (threading.Lock, threading.RLock, threading.Condition):
        thing = make()
        thing.acquire()
        print(thing._at_fork_reinit())
    print(threading.Event()._at_fork_reinit(), threading.Condition()._at_fork_reinit())
    print(event._at_fork_reinit(), event.is_set(), condition._at_fork_reinit(), condition.acquire(False))


def lock_is_new():
    print(threading._active_limbo_lock is not lock, len(threading.enumerate()))
    thread = threading.Thread(target=print, args=("thread of the child",), name="child")
    thread.start()
    thread.join()
    print(thread.is_alive(), threading.active_count())


lock = threading._active_limbo_lock
finished = threading.Thread(target=int)
finished.start()
finished.join()
in_child(main_is_current)
in_child(lock_is_new)
make_event, make_condition = threading.Event, threading.Condition
event, condition = make_event(), make_condition()
event.set()
condition.acquire()
in_child(objects_are_free)
print(threading.active_count(), threading._active_limbo_lock is lock)

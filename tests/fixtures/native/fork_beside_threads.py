"""os.fork() while other threads wait, hold locks and change objects."""
import _thread
import gc
import os
import queue
import signal
import sys
import threading
import time
import traceback
import warnings
import weakref


def in_child(check):
    """Run ``check`` in a forked child and say how that ended."""
    sys.stdout.flush()
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always")
        pid = os.fork()
        if pid == 0:
            code = 1
            try:
                signal.alarm(60)
                check()
                sys.stdout.flush()
                code = 0
            except BaseException:
                traceback.print_exc()
            finally:
                os._exit(code)
    texts = [str(warning.message).replace(f"pid={os.getpid()}", "pid=N") for warning in seen]
    print(check.__name__, os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), texts)


def threads_are_gone():
    print(threading.active_count(), threading.enumerate() == [threading.main_thread()])
    for thread in waiting:
        print(thread.is_alive(), thread.join(), repr(thread).split(",")[1].split()[0])
    print(handle.is_done(), handle.join())


def new_threads_run():
    results = []
    threads = [threading.Thread(target=results.append, args=(number,)) for number in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    print(sorted(results), threading.active_count())


def locks_of_other_threads():
    print(held.locked(), held.acquire(timeout=0.05), nested.acquire(blocking=False))
    held._at_fork_reinit()
    nested._at_fork_reinit()
    print(held.acquire(timeout=5), nested.acquire(timeout=5), nested.acquire(timeout=5))
    held.release()
    nested.release()
    nested.release()
    try:
        nested.release()
    except RuntimeError as error:
        print(error)


def objects_that_others_wait_on():
    print(go.is_set(), go.set(), go.wait(5))
    tasks.put("for the child")
    print(tasks.get(timeout=5), tasks.qsize())
    with changed:
        changed.notify_all()
        print(changed.wait(0.01))


def cycles_are_collected():
    class Node:
        pass

    refs = []
    for _ in range(100):
        node = Node()
        node.itself = node
        refs.append(weakref.ref(node))
    del node
    gc.collect()
    print(sum(ref() is not None for ref in refs))


def forks_again():
    release = threading.Event()
    thread = threading.Thread(target=release.wait)
    thread.start()
    in_child(lambda: print(threading.active_count(), thread.is_alive(), waiting[0].is_alive()))
    release.set()
    thread.join()
    print(threading.active_count())


def is_the_main_thread():
    current = threading.current_thread()
    print(current is threading.main_thread(), current.name, current.is_alive(), waiting[0].is_alive())
    arrived = []
    signal.signal(signal.SIGUSR1, lambda number, frame: arrived.append(signal.Signals(number).name))
    signal.raise_signal(signal.SIGUSR1)
    print(arrived, values.name)


class Value:
    def __del__(self):
        if os.getpid() != parent:
            print("a value of the other thread is dropped")


def hold():
    values.kept = Value()
    with held, nested:
        ready.release()
        go.wait()


def wait_for_change():
    with changed:
        ready.release()
        changed.wait()


def churn():
    kept = {}
    count = 0
    while not stop:
        count += 1
        kept[count % 100] = [str(count)] * 3
        cycle = [kept]
        cycle.append(cycle)
    churned.append(len(kept))


def in_the_middle_of_work():
    made = {number: [number] for number in range(20000)}
    gc.collect()
    text = "".join(str(value[0]) for value in made.values())
    thread = threading.Thread(target=made.clear)
    thread.start()
    thread.join()
    print(len(text), len(made))


sys.stdout.reconfigure(line_buffering=True)  # before what a child writes
parent = os.getpid()
in_child(new_threads_run)
go, ready, held, nested = threading.Event(), threading.Semaphore(0), threading.Lock(), threading.RLock()
changed, tasks, values = threading.Condition(), queue.Queue(), threading.local()
waiting = [threading.Thread(target=target) for target in (hold, wait_for_change, tasks.get, go.wait)]
for thread in waiting:
    thread.start()
handle = _thread.start_joinable_thread(go.wait)
ready.acquire()
ready.acquire()
in_child(threads_are_gone)
in_child(new_threads_run)
in_child(locks_of_other_threads)
in_child(objects_that_others_wait_on)
in_child(cycles_are_collected)
in_child(forks_again)


def fork_here():
    values.name = "of the thread that forked"
    in_child(is_the_main_thread)


forking = threading.Thread(target=fork_here, name="forking")
forking.start()
forking.join()

stop, churned = [], []
busy = [threading.Thread(target=churn) for _ in range(4)]
for thread in busy:
    thread.start()
for _ in range(12):
    in_child(in_the_middle_of_work)
stop.append(True)
for thread in busy:
    thread.join()
print(churned)

with warnings.catch_warnings():
    warnings.simplefilter("error")
    try:
        if os.fork() == 0:
            os._exit(3)
    except DeprecationWarning as error:
        print(type(error).__name__, os.waitstatus_to_exitcode(os.wait()[1]))
with warnings.catch_warnings(record=True) as seen:
    warnings.simplefilter("always")
    pid, terminal = os.forkpty()
    if pid == 0:
        os._exit(4)
    print(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), [str(warning.message).split(", ")[1] for warning in seen])

go.set()
tasks.put(None)
with changed:
    changed.notify_all()
for thread in waiting:
    thread.join()
handle.join()
in_child(new_threads_run)

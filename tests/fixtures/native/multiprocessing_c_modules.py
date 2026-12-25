"""_multiprocessing.SemLock and _posixshmem, the C modules of multiprocessing."""
import _multiprocessing
import _posixshmem
import os
import threading
import time

NAME = f"/pcc{os.getpid()}"
SemLock = _multiprocessing.SemLock
MUTEX, SEMAPHORE = 0, 1


def show(function, *args, **kwargs):
    try:
        print(repr(function(*args, **kwargs)))
    except Exception as error:
        print(type(error).__name__, str(error).replace(NAME, "NAME"))


def semaphores():
    lock = SemLock(SEMAPHORE, 1, 1, NAME, False)
    print(lock.kind, lock.maxvalue, lock.name == NAME, lock._count(), lock._is_mine(), lock._is_zero())
    show(SemLock, SEMAPHORE, 1, 1, NAME, True)
    print(lock.acquire(), lock.acquire(False), lock.acquire(True, 0.05))
    print(lock._count(), lock._is_mine(), lock._is_zero())
    show(lock.release)
    show(lock.release)
    if _multiprocessing.flags.get("HAVE_BROKEN_SEM_GETVALUE"):
        show(lock._get_value)
    again = SemLock._rebuild(0, SEMAPHORE, 1, NAME)
    print(again.acquire(), lock.acquire(False))
    again.release()
    print(lock.acquire(False))
    lock.release()
    _multiprocessing.sem_unlink(NAME)
    show(_multiprocessing.sem_unlink, NAME)
    show(SemLock._rebuild, 0, SEMAPHORE, 1, NAME)


def recursive():
    lock = SemLock(MUTEX, 1, 1, NAME, True)
    print(lock.name, lock.acquire(), lock.acquire(), lock._count())
    lock.release()
    lock.release()
    show(lock.release)
    lock._after_fork()
    with lock as entered:
        print(entered, lock._count())
        other = threading.Thread(target=show, args=(lock.release,))
        other.start()
        other.join()


def waiting():
    lock = SemLock(SEMAPHORE, 0, 5, NAME, True)
    for args in ((), (True, 5)):
        timer = threading.Timer(0.1, lock.release)
        timer.start()
        print(lock.acquire(*args), lock.acquire(timeout=0.01))
        timer.join()
    lock._after_fork()
    print(lock._count())
    show(lock.acquire, True, "a")


def shared_memory():
    flags = os.O_CREAT | os.O_EXCL | os.O_RDWR
    descriptor = _posixshmem.shm_open(NAME, flags, 0o600)
    os.ftruncate(descriptor, 100)
    print(os.fstat(descriptor).st_size >= 100, oct(os.fstat(descriptor).st_mode & 0o777))
    show(_posixshmem.shm_open, NAME, flags, mode=0o600)
    os.close(_posixshmem.shm_open(NAME, os.O_RDONLY))
    os.close(descriptor)
    _posixshmem.shm_unlink(NAME)
    show(_posixshmem.shm_unlink, NAME)
    show(_posixshmem.shm_open, NAME, os.O_RDONLY)
    show(_posixshmem.shm_open, "a\0", 0)
    show(_posixshmem.shm_open, 5, 0)
    show(_posixshmem.shm_unlink, 5)


semaphores()
recursive()
waiting()
for arguments in ((5, 0, 1, NAME), (1, 0, 1, 5), (1, "a", 1, NAME), (1, 0, 1, "a\0b"), (1, 1 << 40, 1, NAME)):
    show(SemLock, *arguments, True)
show(_multiprocessing.sem_unlink, 5)
shared_memory()
print(_multiprocessing.flags, SemLock.SEM_VALUE_MAX)
for module in (_multiprocessing, _posixshmem):
    print([name for name in dir(module) if name[0] != "_"])
print(_posixshmem.__doc__, SemLock.__doc__, SemLock.acquire.__doc__)

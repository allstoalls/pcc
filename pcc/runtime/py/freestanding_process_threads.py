"""Whether this process has had one thread only.

A locked read-modify-write costs about twenty cycles, a plain one about one,
and without a second thread both do the same. The runtime's x86-64 Linux
objects therefore skip the lock prefix while ``pcc_sole_thread`` is positive
(pcc/backend/x86_64_sole_thread.py).

    0   nobody has said that the process has one thread: keep every lock
    1   it has one thread
   -1   it has had more

Only the owned process entry (``_start``) says 1: the kernel starts a program
with one thread, and no other code has run. A thread is started by the owned
``pthread_create`` alone, which says -1 first; the store is before the new
thread's first instruction, and the thread that starts it is not inside a
read-modify-write. From -1 there is no way back. pcc/proof/sole_thread.py
proves that no operation is lost under these rules.

A library that ``dlopen`` maps starts its threads here too: the loader refuses
one that needs any library but the C library, and that is the program's own,
whose only way to a thread is ``pthread_create``. A thread that foreign code
made with a system call of its own has no thread pointer of this C library and
may not call it, as with any C library. So a loaded library alone changes
nothing here, and a program that has compression modules keeps the short way.
"""

from pcc.unsafe import define_global_i32

__pcc_freestanding__ = True

define_global_i32("pcc_sole_thread", 0)
# 1 when a count needs no lock, no probe, no log and no check: what every short
# way of one thread asks first (pcc_gc_counts_alone), in one word. It is 0 before
# pcc_sole_thread leaves 1 (freestanding_runtime_debug.publish_counts_alone).
define_global_i32("pcc_counts_alone", 0)

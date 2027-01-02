"""Whether this process has had one thread only.

A locked read-modify-write costs about twenty cycles, a plain one about one,
and without a second thread both do the same. The runtime's x86-64 Linux
objects therefore skip the lock prefix while ``pcc_sole_thread`` is positive
(pcc/backend/x86_64_sole_thread.py), and the containers skip their locks.

    0   nobody has said that the process has one thread: keep every lock
    1   it has one thread
   -1   it has had more, or may get them without a word

On Linux only the owned process entry (``_start``) says 1: the kernel starts a
program with one thread, and no other code has run. A thread is started by the owned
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

macOS enters a program itself, and its libraries start threads that this
runtime does not see. Those run no code of pcc unless they were given some. So
there the ``main`` of a Python program says 1 (pcc_process_alone in
freestanding_runtime_debug.py, which a C program does without), before any
module runs, and -1 comes before each step that could let another thread in:
the runtime's one ``pthread_create``, the opening of a library that is not part
of pcc, a linked extension, and a module of the program that can call foreign
code by itself (pcc/frontends/python/codegen/process_threads.py). A program
whose ``main`` is not Python's stays at 0. pcc/proof/extract_darwin_threads.py
reads these places.
"""

from pcc.extern import c_abi_export
from pcc.unsafe import define_global_i32, global_addr, store_i32

__pcc_freestanding__ = True

define_global_i32("pcc_sole_thread", 0)
# 1 while no other thread can touch an object: the process has one thread, or
# all others wait in blocking regions (the thread kernel's ``_one_runs_begin``).
# The thread that runs then leaves out container locks and counts without
# atomic steps. ``pcc_sole_thread`` stays what it says: code of a thread that
# waits, or that the runtime never saw, still allocates and has its own
# thread-local variables.
define_global_i32("pcc_one_runs", 0)
# How many containers the thread that runs alone would hold the locks of. It
# lets no other thread run before it is 0.
define_global_i32("pcc_one_runs_holds", 0)
# 1 when a count needs no lock, no probe, no log and no check: what every short
# way of one thread asks first (pcc_gc_counts_alone), in one word. It is 0 before
# pcc_one_runs leaves 1 (freestanding_runtime_debug.publish_counts_alone).
define_global_i32("pcc_counts_alone", 0)


@c_abi_export("pcc_process_foreign")
def pcc_process_foreign() -> None:
    """Code that starts threads by itself may run from now on. The caller is
    inside no container lock and no operation that relies on the word."""
    store_i32(global_addr("pcc_counts_alone"), 0, 0)
    store_i32(global_addr("pcc_one_runs"), 0, 0)
    store_i32(global_addr("pcc_sole_thread"), 0, -1)

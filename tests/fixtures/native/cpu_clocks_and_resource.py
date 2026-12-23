"""The process and thread CPU clocks, and the resource module."""

import resource
import time
from resource import getrusage, RUSAGE_SELF
from time import process_time, thread_time_ns


def show(action):
    try:
        print(action())
    except Exception as error:
        print(type(error).__name__, error)


names = [name for name in dir(resource) if name.isupper() and not name.startswith("_")]
print([(name, getattr(resource, name)) for name in names])
usage = getrusage(RUSAGE_SELF)
print(type(usage).__name__, len(usage), usage.ru_maxrss > 0, usage.ru_utime > 0.0, type(usage.ru_utime), usage[0] == usage.ru_utime)
print(repr(usage).startswith("resource.struct_rusage(ru_utime="), repr(usage).count("="), isinstance(usage, tuple))
print(resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime == 0.0)
print(repr(resource.struct_rusage(range(16))))
print(resource.getrlimit(resource.RLIMIT_CORE), resource.getrlimit(resource.RLIMIT_CPU), resource.getpagesize())
soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
resource.setrlimit(resource.RLIMIT_NOFILE, (100, hard))
print(resource.getrlimit(resource.RLIMIT_NOFILE)[0], resource.getrlimit(resource.RLIMIT_NOFILE)[1] == hard)
resource.setrlimit(resource.RLIMIT_NOFILE, [min(soft, 10240), hard])
for action in (
    lambda: resource.getrusage(77), lambda: resource.getrusage("a"), lambda: resource.getrlimit(99),
    lambda: resource.getrlimit(-1), lambda: resource.setrlimit(resource.RLIMIT_CORE, (5, 1)),
    lambda: resource.setrlimit(resource.RLIMIT_CORE, 5), lambda: resource.setrlimit(resource.RLIMIT_CORE, (1,)),
    lambda: resource.setrlimit(resource.RLIMIT_CORE, ("a", 1)), lambda: resource.setrlimit(99, (1, 1)),
    lambda: resource.setrlimit(resource.RLIMIT_CORE, (-1, -1)),
    lambda: resource.setrlimit(resource.RLIMIT_CORE, (2**70, 1)), lambda: resource.struct_rusage((1, 2)),
    lambda: resource.setrlimit(resource.RLIMIT_CORE, (1.5, 1)), lambda: resource.getrusage(2**40),
    lambda: resource.setrlimit(resource.RLIMIT_CORE, [0, resource.RLIM_INFINITY]),
):
    show(action)
print(resource.error is OSError)
wall, cpu, thread = time.perf_counter(), process_time(), time.thread_time()
total = 0
while process_time() - cpu < 0.05:
    total += 1
time.sleep(0.05)
used, own = process_time() - cpu, time.thread_time() - thread
print(0.05 <= used <= time.perf_counter() - wall, own <= used + 0.001, own > 0.02)
print(type(time.process_time_ns()), type(time.process_time()), type(thread_time_ns()), type(time.thread_time()))
print(abs(time.process_time_ns() / 1e9 - time.process_time()) < 0.01)
usage = getrusage(RUSAGE_SELF)
print(abs(usage.ru_utime + usage.ru_stime - process_time()) < 0.01)

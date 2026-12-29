"""The timer descriptors of Linux."""
import os, select, time


def t(function, *arguments, **options):
    try:
        print(function.__name__, options, "->", function(*arguments, **options))
    except Exception as error:
        print(function.__name__, options, type(error).__name__, error)


fd = os.timerfd_create(time.CLOCK_MONOTONIC, flags=os.TFD_NONBLOCK | os.TFD_CLOEXEC)
t(os.timerfd_create, 1, flags="x"); t(os.timerfd_create, 99); t(os.timerfd_create, "a")
t(os.timerfd_settime, fd, initial=1000.25, interval=1.5)
following, interval = os.timerfd_settime_ns(fd, initial=5_000_000_000_000, interval=7)
print(1000 * 10 ** 9 < following <= 1000_250_000_000, interval)
following, interval = os.timerfd_gettime(fd)
print(4900 < following <= 5000, interval, type(following), type(os.timerfd_gettime_ns(fd)[0]))
for options in ({"initial": -1.0}, {"initial": "x"}, {"initial": 1e300}, {"initial": float("nan")}, {"flags": 99, "initial": 1.0}):
    t(os.timerfd_settime, fd, **options)
for options in ({"initial": -5}, {"initial": 1.5}, {"initial": 2 ** 70}):
    t(os.timerfd_settime_ns, fd, **options)
t(os.timerfd_gettime, 99); t(os.timerfd_gettime, "x"); t(os.timerfd_gettime_ns, 99)
os.timerfd_settime(fd, initial=0.01, interval=0.01)
print(select.select([fd], [], [], 30)[0] == [fd], int.from_bytes(os.read(fd, 8), "little") >= 1)
print(os.timerfd_settime(fd)[1], os.timerfd_gettime(fd))
for function in (os.timerfd_create, os.timerfd_settime, os.timerfd_settime_ns, os.timerfd_gettime, os.timerfd_gettime_ns):
    print(function.__doc__)
os.close(fd)

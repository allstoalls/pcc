# The whole of the time module: zones, clocks by number, text and strptime.
import datetime
import os
import sys
import time


def attempt(function, *args):
    try:
        return function(*args)
    except Exception as error:
        return type(error).__name__ + ": " + str(error)


for zone in ("America/New_York", "Asia/Shanghai", "Australia/Sydney", "Europe/London", "UTC",
             "XXX3YYY,M3.2.0,M11.1.0"):
    os.environ["TZ"] = zone
    time.tzset()
    print(zone, time.tzname, time.timezone, time.altzone, time.daylight)
    print(time.ctime(0), time.ctime(1720000000), time.asctime(time.localtime(1e9)))
    for fields in ((2020, 1, 15, 12, 0, 0), (2020, 7, 15, 12, 0, 0), (2020, 14, -40, 25, 61, -75), (1969, 12, 31, 23, 59, 59)):
        value = time.mktime(fields + (0, 0, -1))
        print(value, time.localtime(value)[:9])
    print(time.mktime((2020, 7, 15, 12, 0, 0, 0, 0, 0)), time.mktime(time.localtime(1e9)))

for name in ("time", "monotonic", "perf_counter", "process_time", "thread_time"):
    info = time.get_clock_info(name)
    print(info)
    assert type(info) is type(sys.implementation)
clocks = {name: getattr(time, name) for name in dir(time) if name.startswith("CLOCK_")}
print(sorted(clocks.items()))
for name, clock in sorted(clocks.items()):
    seconds, nanoseconds, resolution = time.clock_gettime(clock), time.clock_gettime_ns(clock), time.clock_getres(clock)
    print(name, type(seconds).__name__, type(nanoseconds).__name__, abs(nanoseconds / 1e9 - seconds) < 5, 0 < resolution < 1)
print(abs(time.clock_gettime(time.CLOCK_REALTIME) - time.time()) < 5)

for call in (
    (time.get_clock_info, "x"), (time.get_clock_info, 5), (time.clock_gettime, 99), (time.clock_getres, 99),
    (time.clock_gettime, "a"), (time.clock_gettime, 10 ** 20), (time.clock_getres, "a"), (time.clock_getres, 10 ** 20),
    (time.asctime, (1, 2)), (time.asctime, 5), (time.asctime, 1, 2), (time.asctime, (2020, 13, 1, 0, 0, 0, 0, 0, 0)),
    (time.mktime, (1, 2)), (time.mktime, 5), (time.mktime, (10 ** 10, 1, 1, 0, 0, 0, 0, 0, 0)), (time.ctime, "x"),
    (time.clock_settime, 0, "x"), (time.clock_settime, 0, 1e20), (time.clock_settime, 0, 10 ** 20),
    (time.clock_settime, 0, float("nan")), (time.clock_settime_ns, 0, 1.0), (time.clock_settime_ns, 0, 10 ** 30),
    (time.clock_settime, 99, 1.0), (time.strptime, "x"), (time.strptime, 1), (time.strptime, "2020", "%m"),
    (time.strptime, "2020-13", "%Y-%m"), (time.strptime, "1", "%"), (time.strptime, "30 2", "%d %m"),
):
    print(attempt(*call))

os.environ["TZ"] = "America/New_York"
time.tzset()
for text, form in (
    ("Sat Jun 06 16:26:11 1998", "%a %b %d %H:%M:%S %Y"), ("2024-02-29T23:59:58", "%Y-%m-%dT%H:%M:%S"),
    ("10:31 PM", "%I:%M %p"), ("2020 200", "%Y %j"), ("2021 05 3", "%G %V %u"), ("2020 10 1", "%Y %U %w"),
    ("1999-12-31 EST", "%Y-%m-%d %Z"), ("12/25/98", "%D"), ("Monday  3 August", "%A %d %B"),
    ("2020-01-01 +0530", "%Y-%m-%d %z"),
):
    print(attempt(time.strptime, text, form))
print(time.struct_time(range(9)), time._STRUCT_TM_ITEMS, time.strptime("1 Jan 2000", "%d %b %Y").tm_yday)
print(datetime.datetime.strptime("2024-02-29 23:59:58.123456 +02:30", "%Y-%m-%d %H:%M:%S.%f %z"))
print(datetime.date.strptime("2024-02-29", "%Y-%m-%d"), datetime.time.strptime("10:20", "%H:%M"))
print(attempt(datetime.datetime.strptime, "x", "%Y"), attempt(datetime.date.strptime, "10:20", "%H:%M"))
print(time.strftime.__module__, repr(time.mktime), time.asctime.__doc__.splitlines()[0])

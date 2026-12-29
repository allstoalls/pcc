"""``mktime`` for the systems whose C library pcc does not call.

A local time is searched for among the offsets that the zone uses around it,
as the C libraries do: one that a clock change skips is read with the offset
before the change, one that it repeats is the first of the two. A daylight
saving flag that the zone does not have then stands for the offset that it
has at the nearest time with that flag.
"""
from pcc.extern import c_rawptr, extern
from pcc.unsafe import load_i32, load_i64, ptr_is_null, stack_alloc, store_i64

_localtime_r = extern("localtime_r", (c_rawptr, c_rawptr), c_rawptr)
_DAY = 86400
_STEP = 601200  # shorter than any period of daylight saving time
_LIMIT = 268227000  # the zone changes of eight years and a half


def zone_at(seconds):
    """The zone's (offset east of UTC, daylight saving flag) at a time."""
    if not -9223372036854775808 <= seconds < 9223372036854775808:
        raise OverflowError("mktime argument out of range")
    clock = stack_alloc(8)
    record = stack_alloc(64)
    store_i64(clock, 0, seconds)
    if ptr_is_null(_localtime_r(clock, record)):
        raise OverflowError("mktime argument out of range")
    return load_i64(record, 40), load_i32(record, 32)


def _civil_seconds(year, month, day, hour, minute, second):
    """Seconds from the epoch to a date and time in UTC, any field out of range."""
    year += month // 12
    month %= 12
    # Days since 1 March of the year 0, whose months end with February.
    if month < 2:
        year -= 1
        month += 12
    days = 365 * year + year // 4 - year // 100 + year // 400 + (153 * (month - 2) + 2) // 5 + day - 1
    return (days - 719468) * _DAY + hour * 3600 + minute * 60 + second


def seconds(year, month, day, hour, minute, second, saving, zone=zone_at):
    """The time of a local date; ``month`` counts from 0 and ``saving`` is
    below 0 when the caller does not know whether daylight saving time applies."""
    local = _civil_seconds(year, month, day, hour, minute, second)
    before = zone(local - _DAY)[0]
    after = zone(local + _DAY)[0]
    found = []
    for offset in (before, after) if before >= after else (after, before):
        if zone(local - offset)[0] == offset and local - offset not in found:
            found.append(local - offset)
    nearest = found[0] if found else local - before
    if saving < 0:
        return nearest
    wanted = 1 if saving > 0 else 0
    for one in found:
        if (zone(one)[1] != 0) == (wanted == 1):
            return one
    distance = _STEP
    while distance < _LIMIT:
        for one in (nearest - distance, nearest + distance):
            try:
                offset, flag = zone(one)
            except OverflowError:
                continue
            if (flag != 0) == (wanted == 1):
                return local - offset
        distance += _STEP
    # The zone has no other flag: one hour of daylight saving time.
    return nearest - 3600 if wanted else nearest + 3600


def _mktime(record):
    """The seconds since the epoch of a struct tm in local time."""
    return seconds(load_i32(record, 20) + 1900, load_i32(record, 16), load_i32(record, 12), load_i32(record, 8),
                   load_i32(record, 4), load_i32(record, 0), load_i32(record, 32))


def _read_zone():
    """localtime_r reads TZ at each call."""

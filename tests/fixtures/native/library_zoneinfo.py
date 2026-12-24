import zoneinfo, copy, pickle, io, sys, os
from datetime import datetime, timedelta, time, timezone
from zoneinfo import ZoneInfo
UTC = timezone.utc
for key in ("Europe/Berlin", "America/New_York", "Asia/Shanghai", "Australia/Lord_Howe", "UTC", "Africa/Casablanca", "Asia/Kathmandu", "America/St_Johns", "Europe/Dublin"):
    z = ZoneInfo(key); print(key, repr(z), str(z), z.key, z is ZoneInfo(key))
    for when in (datetime(1900, 1, 1), datetime(1950, 7, 1), datetime(2020, 1, 15, 12), datetime(2020, 7, 15, 12), datetime(2020, 10, 25, 2, 30), datetime(2020, 10, 25, 2, 30, fold=1), datetime(2020, 3, 29, 2, 30), datetime(2037, 12, 31), datetime(2099, 7, 1), datetime(2099, 1, 1)):
        t = when.replace(tzinfo=z); u = t.astimezone(UTC); print(" ", t.isoformat(), t.tzname(), t.utcoffset(), t.dst(), u.isoformat(), u.astimezone(z).isoformat(), u.astimezone(z).fold)
z = ZoneInfo("Europe/Berlin"); t = datetime(2020, 10, 24, 12, tzinfo=z); print(t + timedelta(days=1), (t + timedelta(days=1)).utcoffset(), time(1, 2, tzinfo=z).utcoffset(), time(1, 2, tzinfo=ZoneInfo("UTC")).utcoffset())
print(ZoneInfo.no_cache("UTC") is ZoneInfo("UTC"), pickle.loads(pickle.dumps(z)) is z, copy.copy(z) is z, hash(z) == hash(ZoneInfo("Europe/Berlin")), z == ZoneInfo("Europe/Paris"))
ZoneInfo.clear_cache(only_keys=["UTC"]); ZoneInfo.clear_cache(); print(ZoneInfo("Europe/Berlin") is z)
names = zoneinfo.available_timezones(); print(type(names), len(names) > 400, "Europe/Berlin" in names, "posixrules" in names, sorted(names)[:3])
print(type(zoneinfo.TZPATH), all(os.path.isabs(p) for p in zoneinfo.TZPATH), zoneinfo.__all__)
with open(next(p for p in (os.path.join(d, "Asia/Tokyo") for d in zoneinfo.TZPATH) if os.path.exists(p)), "rb") as f: data = f.read()
k = ZoneInfo.from_file(io.BytesIO(data), key="Mine"); n = ZoneInfo.from_file(io.BytesIO(data)); print(repr(k), datetime(2020, 1, 1, tzinfo=k), n.key, repr(n).startswith("zoneinfo.ZoneInfo.from_file(<"), datetime(1948, 8, 1, tzinfo=n).tzname())
for c in (lambda: ZoneInfo("No/Such"), lambda: ZoneInfo("../etc/passwd"), lambda: ZoneInfo("/etc/passwd"), lambda: ZoneInfo.from_file(io.BytesIO(b"bad data")), lambda: pickle.dumps(n), lambda: ZoneInfo(3), lambda: zoneinfo.reset_tzpath(to="/a"), lambda: zoneinfo.reset_tzpath(to=("a",)), lambda: zoneinfo.nothing):
    try: print(c())
    except Exception as e: print(type(e).__name__, str(e).split("object at")[0])
zoneinfo.reset_tzpath(to=()); print(zoneinfo.TZPATH); zoneinfo.reset_tzpath(); print(len(zoneinfo.TZPATH) > 0)
class Sub(ZoneInfo): pass
print(repr(Sub("UTC")), Sub("UTC") is Sub("UTC"), Sub("UTC") is ZoneInfo("UTC"), issubclass(zoneinfo.ZoneInfoNotFoundError, KeyError))

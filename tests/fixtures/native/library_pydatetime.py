# _pydatetime, datetime in Python, against the module programs use.
import _pydatetime as p, datetime as d
for module in (p, d):
    day = module.date(2026, 12, 25); moment = module.datetime(2026, 12, 25, 3, 4, 5, 678, tzinfo=module.timezone(module.timedelta(hours=5, minutes=30), "IST"))
    print(day, repr(day), day.isocalendar(), day.strftime("%A %d %B %Y"), day + module.timedelta(days=10), day - module.date(2025, 1, 1), day.weekday(), day.toordinal())
    print(moment, repr(moment), moment.isoformat(timespec="milliseconds"), moment.astimezone(module.timezone.utc), moment.utcoffset(), moment.tzname(), moment.timestamp())
    print(module.datetime.fromisoformat("2026-12-25T03:04:05.123456+05:30"), module.time.fromisoformat("04:05:06Z"), module.date.fromisoformat("2026-W52-5"), module.datetime.strptime("25/12/26 07", "%d/%m/%y %H"))
    print(module.timedelta(days=-1, seconds=5, microseconds=7), repr(module.timedelta(1.5)), module.timedelta(hours=7) // module.timedelta(minutes=2), module.timedelta.max, module.time(3, 4, fold=1), hash(day) == hash(module.date(2026, 12, 25)))
    for call in (lambda: module.date(2026, 2, 30), lambda: module.time(25), lambda: day < 5, lambda: module.datetime.fromisoformat("nope"), lambda: moment - module.datetime(2020, 1, 1)):
        try:
            call()
        except (ValueError, TypeError) as error:
            print(type(error).__name__, error)

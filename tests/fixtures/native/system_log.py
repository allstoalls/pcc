# syslog: nothing is written to the system's log, the mask lets no message through.
import sys
import syslog

events = []
sys.addaudithook(lambda name, arguments: events.append((name, arguments)) if name.startswith("syslog.") else None)
print(syslog.setlogmask(0) == syslog.LOG_UPTO(syslog.LOG_DEBUG), syslog.setlogmask(0))
sys.argv[0] = "/some/where/program"
syslog.syslog("100% %s sent")
syslog.syslog(syslog.LOG_ERR | syslog.LOG_LOCAL3, "second")
syslog.closelog()
syslog.closelog()
syslog.openlog("name", logoption=syslog.LOG_PID, facility=syslog.LOG_MAIL)
syslog.openlog("other")
syslog.syslog("é")
syslog.closelog()
for call in (lambda: syslog.syslog(), lambda: syslog.syslog(1, 2), lambda: syslog.syslog("a\0b"),
             lambda: syslog.openlog(3), lambda: syslog.openlog(None), lambda: syslog.setlogmask("x"),
             lambda: syslog.setlogmask(1.5), lambda: syslog.LOG_MASK(None), lambda: syslog.syslog(None),
             lambda: syslog.syslog("a", "b"), lambda: syslog.openlog("a\0b")):
    try:
        print(call())
    except (TypeError, ValueError) as error:
        print(type(error).__name__, error)
print(events)
print({name: value for name, value in vars(syslog).items() if name.startswith("LOG_") and isinstance(value, int)})
print(syslog.LOG_MASK(3), syslog.LOG_UPTO(5), syslog.__doc__ is None or "syslog" in syslog.__doc__)

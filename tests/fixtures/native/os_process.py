"""The process, its environment and the types of os."""
import os, sys
print(os.getpid() > 0, os.getppid() > 0, os.getpgid(0) == os.getpgrp(), os.getsid(0) > 0, os.getuid() == os.geteuid(), os.getgid() == os.getegid())
print(all(isinstance(g, int) for g in os.getgroups()), type(os.getlogin()) if os.isatty(0) else "")
print(os.getpriority(os.PRIO_PROCESS, 0) == os.nice(0), len(os.getloadavg()), all(isinstance(x, float) for x in os.getloadavg()))
print(os.setpriority(os.PRIO_PROCESS, 0, os.getpriority(os.PRIO_PROCESS, 0)))
u = os.uname(); print(type(u), u.sysname == u[0], len(u), repr(u).startswith("posix.uname_result(sysname="), u.sysname, u.machine)
t = os.times(); print(type(t), len(t), t.user >= 0, t.elapsed == t[4], repr(t).startswith("posix.times_result(user="))
print(os.sched_yield(), os.cpu_count() == os.process_cpu_count(), os.sched_get_priority_max(1) >= os.sched_get_priority_min(1))
print(os.strerror(2), os.strerror(99999), os.ctermid(), len(os.urandom(7)), os.urandom(0))
print(os.name, os.sep, os.altsep, os.extsep, os.pathsep, os.linesep == "\n", os.curdir, os.pardir, os.defpath, os.devnull, os.error is OSError, os.supports_bytes_environ)
print(os.SEEK_SET, os.SEEK_CUR, os.SEEK_END, os.EX_OK, os.EX_USAGE, os.EX_NOPERM, os.P_ALL, os.WNOHANG, os.F_LOCK, os.F_TEST, os.PRIO_USER, os.TMP_MAX > 0, os.NGROUPS_MAX > 0)
print(os.O_RDONLY, os.O_WRONLY, os.O_RDWR, all(isinstance(getattr(os, n), int) for n in dir(os) if n[:2] in ("O_", "EX", "ST", "RT", "F_", "P_")))
# The environment
os.environ["PCC_A"] = "é"; print(os.environ["PCC_A"], os.environb[b"PCC_A"], os.getenvb(b"PCC_A"), os.getenv("PCC_A"), "PCC_A" in os.environ, b"PCC_A" in os.environb)
os.environb[b"PCC_B"] = b"\xff"; print(ascii(os.environ["PCC_B"]), os.getenvb(b"NOPE"), os.getenvb(b"NOPE", 3), os.getenv("NOPE", 4))
os.putenv("PCC_C", "x"); os.unsetenv("PCC_C"); print(os.getenv("PCC_C"))
print(os.environ.setdefault("PCC_A", "z"), os.environ.setdefault("PCC_D", "z"), os.environ.pop("PCC_D"), os.environ.pop("PCC_D", None))
os.environ.update({"PCC_E": "1"}, PCC_F="2"); os.environ |= {"PCC_G": "3"}; print([os.environ[k] for k in ("PCC_E", "PCC_F", "PCC_G")], type(os.environ | {"a": "b"}), ({"a": "b"} | os.environ)["a"])
del os.environ["PCC_E"]
for call in (lambda: os.environ["PCC_E"], lambda: os.environb[b"PCC_E"], lambda: os.environ.pop("PCC_E"), lambda: os.environ.__setitem__("a", 1), lambda: os.environ.__setitem__(1, "a"), lambda: os.environ[1], lambda: os.environb["a"], lambda: os.environ.__delitem__("PCC_E"), lambda: os.putenv("a=b", "c"), lambda: os.putenv(1, "c"), lambda: os.environ.__setitem__("a=b", "c"), lambda: os.environ.__setitem__("", "c"), lambda: os.unsetenv("a=b"), lambda: os.putenv("a\0b", "c")):
    try: print(call())
    except Exception as e: print(type(e).__name__, e)
print(len(os.environ) == len(list(os.environ)) == len(os.environ.keys()) == len(os.environ.copy()), type(os.environ.copy()), os.environ == dict(os.environ), ("PCC_F", "2") in os.environ.items(), "2" in os.environ.values(), sorted(os.environ) == sorted(os.environ.keys()))
saved = dict(os.environ); os.environ.clear(); print(len(os.environ), repr(os.environ), os.environ.get("HOME")); os.environ["X"] = "1"; print(repr(os.environ), repr(os.environb), os.environ.popitem()); os.environ.update(saved)
print(os.get_exec_path({"PATH": "/a:/b"}), os.get_exec_path({b"PATH": b"/a:/c"}), os.get_exec_path({})); os.reload_environ(); print(os.environ["PCC_F"])
try: os.get_exec_path({"PATH": "/a", b"PATH": b"/c"})
except ValueError as e: print(e)
# Names and types
class P:
    def __fspath__(self): return "p"
print(os.fspath(P()), os.fspath(b"x"), isinstance(P(), os.PathLike), isinstance("x", os.PathLike), issubclass(P, os.PathLike), os.PathLike[str], os.fsencode("é\udcff"), ascii(os.fsdecode(b"\xff")), os.fsencode(P()))
for bad in (1, None):
    for f in (os.fspath, os.fsencode, os.fsdecode):
        try: f(bad)
        except TypeError as e: print(e)
s = os.stat(__file__); print(type(s), len(s), s.n_fields, s.n_sequence_fields, s.st_mode == s[0], repr(s).startswith("os.stat_result(st_mode="), os.stat_result(range(10)).st_mtime, os.stat_result(range(10)) == tuple(range(10)))
print(os.terminal_size((80, 24)), os.terminal_size((80, 24)).lines, os.stat_result.__name__, os.stat_result.__module__, os.DirEntry, os.PathLike.__module__)
try: os.stat_result((1, 2))
except TypeError as e: print(e)
a, b = os.openpty(); print(os.isatty(a), os.isatty(b), os.ttyname(b)[:5], os.get_terminal_size(b)); os.close(a); os.close(b)
for call in (lambda: os.ttyname(99), lambda: os.get_terminal_size(99), lambda: os.tcgetpgrp(99), lambda: os.kill(0, 99), lambda: os.killpg(os.getpgrp(), 99), lambda: os.getpgid(-5), lambda: os.setuid(-2), lambda: os.setuid(2 ** 40), lambda: os.setgroups(5), lambda: os.getpriority(9, 0)):
    try: print(call())
    except Exception as e: print(type(e).__name__, e)

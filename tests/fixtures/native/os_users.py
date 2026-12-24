"""The user and group databases, and the resource limits."""
import grp, os, pwd, resource, sys
me = pwd.getpwuid(os.getuid()); print(me == pwd.getpwnam(me.pw_name), type(me), len(me), me.pw_dir == os.path.expanduser("~"), me[2] == os.getuid(), me.pw_uid, me.pw_shell)
print(pwd.getpwnam("root"), pwd.getpwuid(0)[:4], pwd.getpwnam("root").n_fields, sorted(pwd.__all__) if hasattr(pwd, "__all__") else None)
print(grp.getgrgid(0), grp.getgrnam("wheel") if sys.platform == "darwin" else None, type(grp.getgrgid(0)), grp.getgrgid(id=0).gr_mem, grp.getgrnam(name="daemon").gr_gid)
everybody = pwd.getpwall(); print(len(everybody) > 20, "root" in [p.pw_name for p in everybody], len({p.pw_name for p in everybody}))
groups = grp.getgrall(); print(len(groups) > 20, "daemon" in [g.gr_name for g in groups], type(groups[0].gr_mem))
print(os.path.expanduser("~root/x"), os.path.expanduser("~nobody-here/x"), os.path.expanduser(b"~daemon"))
for call in (lambda: pwd.getpwnam("nobody here"), lambda: pwd.getpwuid(123456789), lambda: pwd.getpwuid(-1), lambda: pwd.getpwuid(-2), lambda: pwd.getpwuid(2 ** 40), lambda: pwd.getpwuid("a"), lambda: pwd.getpwuid(1.0), lambda: pwd.getpwnam(b"x"), lambda: pwd.getpwnam("a\0b"), lambda: pwd.getpwnam(3),
             lambda: grp.getgrnam("nobody here"), lambda: grp.getgrgid(123456789), lambda: grp.getgrgid(-1), lambda: grp.getgrgid(-2), lambda: grp.getgrgid(2 ** 40), lambda: grp.getgrgid("a"), lambda: grp.getgrgid(1.5), lambda: grp.getgrnam(b"x"), lambda: grp.getgrnam("a\0b"), lambda: pwd.struct_passwd((1, 2)), lambda: pwd.struct_passwd(range(7)), lambda: grp.struct_group(range(4)), lambda: grp.struct_group("abcd").gr_passwd,
             lambda: resource.getrlimit(99), lambda: resource.getrlimit(-1), lambda: resource.getrusage(7), lambda: resource.setrlimit(8, (1,)), lambda: resource.setrlimit(8, (2 ** 70, 1)), lambda: resource.setrlimit(resource.RLIMIT_CORE, (5, 4)), lambda: resource.setrlimit(8, 3), lambda: resource.getrlimit("a")):
    try: print(call())
    except Exception as e: print(type(e).__name__, e)
u = resource.getrusage(resource.RUSAGE_SELF); print(type(u), len(u), u.ru_utime == u[0], u.ru_maxrss > 1000)
soft, hard = resource.getrlimit(resource.RLIMIT_CORE); resource.setrlimit(resource.RLIMIT_CORE, (0, hard)); print(resource.getrlimit(resource.RLIMIT_CORE)[0], resource.getpagesize() == os.sysconf("SC_PAGESIZE"), resource.error is OSError, resource.RLIM_INFINITY)
print([n for n in dir(resource) if n[0] != "_"]); print([n for n in dir(pwd) if n[0] != "_"], [n for n in dir(grp) if n[0] != "_"])

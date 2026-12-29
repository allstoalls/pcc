"""Arguments and errors of the process functions of os, with their texts."""
import os, sys, signal
def t(f, *a, **k):
    try:
        r = f(*a, **k)
        if f in (os.posix_spawn, os.posix_spawnp): os.waitpid(r, 0); r = "a process"
        print(f.__name__, a, k, "->", r)
    except BaseException as e:
        print(f.__name__, a, k, type(e).__name__, e, "|", getattr(e, "filename", "-"))
for f in (os.WCOREDUMP, os.WIFCONTINUED, os.WIFSTOPPED, os.WIFSIGNALED, os.WIFEXITED, os.WEXITSTATUS, os.WTERMSIG, os.WSTOPSIG, os.waitstatus_to_exitcode):
    for s in (0, 256, 9, 137, 0x117f, 0x137f, 0xffff, 0x1500, -1, 65536):
        t(f, s)
t(os.WIFEXITED, "x"); t(os.WIFEXITED, 2**40); t(os.waitstatus_to_exitcode, "x"); t(os.waitstatus_to_exitcode, 2**40)
t(os.wait); t(os.waitpid, -1, os.WNOHANG); t(os.waitpid, 1, 0); t(os.waitpid, "x", 0); t(os.wait3, 0); t(os.wait4, -1, 0); t(os.waitid, os.P_ALL, 0, os.WEXITED)
t(os.waitid, os.P_PID, 1, os.WEXITED); t(os.waitid, 99, 0, os.WEXITED); t(os.waitid, os.P_ALL, 0, 0)
t(os.execv, "/nope", ["a"]); t(os.execv, 1, ["a"]); t(os.execv, "/nope", "a"); t(os.execv, "/nope", []); t(os.execv, "/nope", [""]); t(os.execv, "/nope", [1]); t(os.execv, "/nope", ["a\0b"]); t(os.execv, "/no\0pe", ["a"]); t(os.execv, b"/nope", (b"a",))
t(os.execve, "/nope", ["a"], {}); t(os.execve, 1.5, ["a"], {}); t(os.execve, "/nope", "a", {}); t(os.execve, "/nope", [], {}); t(os.execve, "/nope", [""], {}); t(os.execve, "/nope", ["a"], None); t(os.execve, "/nope", ["a"], 5); t(os.execve, "/nope", ["a"], {1: "a"}); t(os.execve, "/nope", ["a"], {"a": 1}); t(os.execve, "/nope", ["a"], {"a=": "1"}); t(os.execve, "/nope", ["a"], {"": "1"}); t(os.execve, "/nope", ["a"], {"a\0": "1"}); t(os.execve, "/nope", ["a"], [1]); t(os.execve, "/nope", ["a", 5], {}); t(os.execve, 7, ["a"], {})
t(os.execvp, "nope-prog", ["a"]); t(os.execvpe, "nope-prog", ["a"], {"PATH": "/x"}); t(os.execlp, "nope-prog", "a"); t(os.execle, "/nope", "a", {}); t(os.execl, "/nope", "a"); t(os.execv, "/tmp", ["a"]); t(os.execvp, "/tmp", ["a"])
for f in (os.posix_spawn, os.posix_spawnp):
    t(f, "/nope", ["a"], {}); t(f, 1, ["a"], {}); t(f, "/nope", "a", {}); t(f, "/nope", [], {}); t(f, "/nope", [""], {}); t(f, "/nope", ["a"], 5); t(f, "/nope", ["a"], {"a=": "1"})
    for fa in (5, [1], [()], [(99,)], [("x",)], [(os.POSIX_SPAWN_OPEN, 1)], [(os.POSIX_SPAWN_OPEN, "x", "y", 0, 0)], [(os.POSIX_SPAWN_CLOSE,)], [(os.POSIX_SPAWN_CLOSE, "x")], [(os.POSIX_SPAWN_DUP2, 1)], [(os.POSIX_SPAWN_DUP2, 77, 1)], [(os.POSIX_SPAWN_OPEN, 1, 5, 0, 0)], [(os.POSIX_SPAWN_OPEN, 1, "/nope2", 0, 0)], [(os.POSIX_SPAWN_CLOSE, 77)], [[os.POSIX_SPAWN_CLOSE, 77]], None):
        t(f, "/usr/bin/true" if fa == [(os.POSIX_SPAWN_CLOSE, 77)] else "/nope", ["a"], {}, file_actions=fa)
    t(f, "/nope", ["a"], {}, setpgroup="x"); t(f, "/nope", ["a"], {}, setsigmask=5); t(f, "/nope", ["a"], {}, setsigmask=[0]); t(f, "/nope", ["a"], {}, setsigmask=["x"]); t(f, "/nope", ["a"], {}, setsigdef=[99]); t(f, "/nope", ["a"], {}, setsigdef=[-1]); t(f, "/nope", ["a"], {}, scheduler=(1, None)); t(f, "/nope", ["a"], {}, resetids="x"); t(f, "/nope", ["a"], {}, setsid="x")
t(os.spawnv, os.P_WAIT, "/nope", ["a"]); t(os.spawnv, os.P_WAIT, "/nope", "a"); t(os.spawnv, os.P_WAIT, "/nope", []); t(os.spawnv, os.P_WAIT, "/nope", [""]); t(os.spawnv, os.P_WAIT, "/nope", ["a", 1]); t(os.spawnl, os.P_WAIT, "/bin/sh", "sh", "-c", "exit 3"); t(os.spawnl, os.P_WAIT, "/bin/sh", "sh", "-c", "kill -9 $$"); t(os.spawnlp, os.P_WAIT, "sh", "sh", "-c", "exit 4"); t(os.spawnle, os.P_WAIT, "/bin/sh", "sh", "-c", "exit $X", {"X": "7"}); t(os.spawnlpe, os.P_WAIT, "sh", "sh", "-c", "exit $X", {"X": "8", "PATH": "/bin"}); t(os.spawnvpe, os.P_WAIT, "sh", ["sh", "-c", "exit $X"], {"X": "9", "PATH": "/x"})
t(os.system, "exit 3"); t(os.system, 1); t(os.system, "a\0b"); t(os.system, b"exit 4"); t(os.system, "kill -15 $$")
t(os.popen, 1); t(os.popen, "true", "x"); t(os.popen, "true", "r", 0); t(os.popen, "true", "r", None)
t(os.register_at_fork); t(os.register_at_fork, before=1); t(os.register_at_fork, after_in_child="x"); t(os.register_at_fork, before=None); t(os.register_at_fork, 1)
print(os.waitstatus_to_exitcode.__doc__.strip()); print(os.get_exec_path({"PATH": "/a:/b"}), os.get_exec_path({}))

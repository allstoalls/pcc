"""fork, wait, exec, spawn, system and popen of os."""
import os, signal, sys, tempfile
def show(*values, flush=True): print(*values, flush=True)
os.chdir(tempfile.mkdtemp())
# fork and wait
def child(work):
    sys.stdout.flush()
    pid = os.fork()
    if pid == 0:
        code = 99
        try: code = work() or 0
        finally:
            sys.stdout.flush(); os._exit(code)
    return pid
show("status", os.waitpid(child(lambda: 7), 0)[1], os.waitstatus_to_exitcode(os.wait3(0)[1]) if child(lambda: 5) else None)
pid = child(lambda: os.kill(os.getpid(), signal.SIGTERM)); found, status = os.waitpid(pid, 0); show(found == pid, os.WIFSIGNALED(status), os.WTERMSIG(status), os.waitstatus_to_exitcode(status))
pid = child(lambda: show("in the child", os.getppid() == parent)) if (parent := os.getpid()) else 0; found, status, usage = os.wait4(pid, 0); show(found == pid, status, type(usage), len(usage), usage.ru_maxrss > 0, usage.ru_utime >= 0)
pid = child(lambda: 3); r = os.waitid(os.P_PID, pid, os.WEXITED); show(type(r), r.si_pid == pid, r.si_uid == os.getuid(), r.si_signo == signal.SIGCHLD, r.si_status, r.si_code == os.CLD_EXITED, len(r))
rd, wr = os.pipe(); pid = child(lambda: os.read(rd, 1) and 0); show(os.waitpid(pid, os.WNOHANG), os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG)); os.write(wr, b"x"); show(os.waitpid(pid, 0)[1]); os.close(rd); os.close(wr)
log = []
os.register_at_fork(before=lambda: log.append("before1"), after_in_child=lambda: log.append("child1"), after_in_parent=lambda: log.append("parent1"))
os.register_at_fork(before=lambda: log.append("before2"), after_in_child=lambda: log.append("child2"), after_in_parent=lambda: log.append("parent2"))
os.waitpid(child(lambda: show(log)), 0); show(log)
data = {i: str(i) * 10 for i in range(2000)}
def busy():
    more = [dict(data) for _ in range(20)]
    show(sum(len(m) for m in more), len(data))
os.waitpid(child(busy), 0)
# A session, a terminal
pid, fd = os.forkpty()
if pid == 0:
    show("tty", os.isatty(0), os.getsid(0) == os.getpid(), flush=True); os._exit(0)
text = b""
while True:
    try: part = os.read(fd, 100)
    except OSError: break
    if not part: break
    text += part
show(text, os.waitpid(pid, 0)[1]); os.close(fd)
# exec
def run(work): return os.waitstatus_to_exitcode(os.waitpid(child(work), 0)[1])
show(run(lambda: os.execv("/bin/sh", ["sh", "-c", "echo execv $0 $1", "a", "b c"])))
show(run(lambda: os.execve("/bin/sh", ["sh", "-c", "echo execve $X $HOME"], {"X": "1", b"HOME": b"h"})))
show(run(lambda: os.execvp("sh", ["sh", "-c", "exit 4"])), run(lambda: os.execlp("sh", "sh", "-c", "exit 5")), run(lambda: os.execle("/bin/sh", "sh", "-c", "exit $X", {"X": "6"})), run(lambda: os.execvpe("sh", ["sh", "-c", "exit $X"], {"X": "7", "PATH": "/bin"})), run(lambda: os.execl("/nope", "x")))
os.environ["PCC_X"] = "from here"; show(run(lambda: os.execl("/bin/sh", "sh", "-c", "echo $PCC_X")))
# spawn
show(os.spawnv(os.P_WAIT, "/bin/echo", ["echo", "spawnv"]), os.spawnlp(os.P_WAIT, "echo", "echo", "spawnlp"))
pid = os.spawnl(os.P_NOWAIT, "/bin/sh", "sh", "-c", "exit 9"); show(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]))
sys.stdout.flush()
out = os.open("out", os.O_CREAT | os.O_RDWR)
def spawn(f, *a, **k): return os.waitstatus_to_exitcode(os.waitpid(f(*a, **k), 0)[1])
show(spawn(os.posix_spawn, "/bin/sh", ["sh", "-c", "echo one; echo two >&2; cat"], os.environ, file_actions=[(os.POSIX_SPAWN_DUP2, out, 1), (os.POSIX_SPAWN_DUP2, 1, 2), (os.POSIX_SPAWN_OPEN, 0, "/dev/null", os.O_RDONLY, 0), (os.POSIX_SPAWN_CLOSE, out)]))
show(os.pread(out, 100, 0)); os.close(out)
show(spawn(os.posix_spawnp, "sh", ("sh", "-c", "exit $X"), {"X": "12"}), spawn(os.posix_spawn, "/bin/sh", ["sh", "-c", "test $(ps -o pgid= -p $$) -eq $$"], None, setpgroup=0), spawn(os.posix_spawn, "/bin/sh", ["sh", "-c", "exit 3"], None, setsid=True, resetids=True))
signal.signal(signal.SIGUSR1, signal.SIG_IGN)
kill = ["sh", "-c", "kill -USR1 $$; exit 0"]
show(spawn(os.posix_spawn, "/bin/sh", kill, None), spawn(os.posix_spawn, "/bin/sh", kill, None, setsigdef=[signal.SIGUSR1]), spawn(os.posix_spawn, "/bin/sh", ["sh", "-c", "kill -TERM $$; exit 2"], None, setsigmask=[signal.SIGTERM]))
for path in (os.posix_spawn, os.posix_spawnp):
    try: path("/nope", ["x"], None)
    except OSError as e: show(e, e.filename)
try: os.wait()
except ChildProcessError as e: show(e)
# system and popen
show(os.system("echo from system; exit 2"), os.system(b"true"))
with os.popen("echo é; echo b") as p: show(p.read().split())
p = os.popen("cat; exit 3", "w"); show(p.write("typed\n")); show(p.close(), p.close())
p = os.popen("printf 'a\\nb\\n'"); show(list(p), p.close(), p.closed)
show([line for line in os.popen("echo x", "r", 1)])
pid = child(lambda: os.abort()); show(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]))
# an object that only a hook holds goes while os still works
class Waiter:
    def __init__(self): self.pid = child(lambda: 0)
    def hook(self): pass
    def __del__(self, waitpid=os.waitpid): assert waitpid(self.pid, 0) == (self.pid, 0)
os.register_at_fork(after_in_child=Waiter().hook)

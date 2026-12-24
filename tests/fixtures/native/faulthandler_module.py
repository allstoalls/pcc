"""faulthandler: tracebacks to files, fatal and user signals, the watchdog."""
import faulthandler, io, os, re, signal, sys, tempfile, threading, time


folder = tempfile.mkdtemp()


def report(): return open(os.path.join(folder, "report"), "w+b")


def r(f, *a, **k):
    try: print(repr(f(*a, **k)))
    except Exception as e: print(type(e).__name__, e)


def clean(text):
    text = re.sub(r"0x[0-9a-f]{16}( \[[^\]\n]*\])?", "0xID", text); return re.sub(r'File ".*?([^/"]+)", line', r'File "\1", line', text)


def shown(f, *a, **k):
    with report() as out:
        f(*a, file=out, **k); out.seek(0); print(clean(out.read().decode())); return out


print([n for n in dir(faulthandler) if not n.startswith("_")], faulthandler.__doc__, faulthandler.is_enabled(), faulthandler.disable()); print([getattr(faulthandler, n).__doc__ for n in dir(faulthandler) if not n.startswith("_")])


def outer(depth):
    if depth: return outer(depth - 1)
    shown(faulthandler.dump_traceback, all_threads=False)
    shown(faulthandler.dump_traceback)


class Holder:
    def method(self):
        outer(2)


Holder().method()


def deep(n):
    if n: return deep(n - 1)
    with report() as out:
        faulthandler.dump_traceback(out, False); out.seek(0); text = out.read().decode(); print(text.count("in deep"), text.count("\n"))


deep(150)
for f in (lambda: faulthandler.dump_traceback(-1), lambda: faulthandler.dump_traceback("name"), lambda: faulthandler.dump_traceback(io.StringIO()), lambda: faulthandler.dump_traceback(1.5), lambda: faulthandler.dump_traceback(1 << 40), lambda: faulthandler.enable(-1), lambda: faulthandler.register(signal.SIGSEGV), lambda: faulthandler.register(99), lambda: faulthandler.register("a"), lambda: faulthandler.unregister(signal.SIGSEGV), lambda: faulthandler.unregister(0), lambda: faulthandler.unregister(signal.SIGUSR1), lambda: faulthandler.register(signal.SIGKILL, 1),
          lambda: faulthandler.dump_traceback_later(0), lambda: faulthandler.dump_traceback_later(-1), lambda: faulthandler.dump_traceback_later("a"), lambda: faulthandler.dump_traceback_later(float("nan")), lambda: faulthandler.dump_traceback_later(1e30), lambda: faulthandler.dump_traceback_later(1, file=-1), faulthandler.cancel_dump_traceback_later): r(f)
class NoFlush:
    def fileno(self): return self.number
    def flush(self): raise OSError("no")


n = NoFlush(); n.number = "a"; r(faulthandler.dump_traceback, n); n.number = -1; r(faulthandler.dump_traceback, n)
err, sys.stderr = sys.stderr, None; r(faulthandler.dump_traceback); r(faulthandler.enable); sys.stderr = err
# other threads
go, stop = threading.Event(), threading.Event()


def waiting(): go.set(); stop.wait()


t = threading.Thread(target=waiting); t.start(); go.wait(); time.sleep(0.05)
with report() as out:
    faulthandler.dump_traceback(out); out.seek(0); text = clean(out.read().decode()); print(text.count("Thread 0xID (most recent call first):"), text.count("Current thread 0xID (most recent call first):"), "in waiting" in text, text.count("\n\n"))
    out.seek(0); out.truncate(); faulthandler.dump_traceback(out, max_threads=1); out.seek(0); text = clean(out.read().decode()); print(text.count("most recent call first"), text.endswith("...\n"))
# a user's signal
with report() as out:
    got = []; signal.signal(signal.SIGUSR1, lambda n, f: got.append(n)); print(faulthandler.register(signal.SIGUSR1, out, all_threads=False))

    def sender(): signal.raise_signal(signal.SIGUSR1)
    sender(); print(got); print(faulthandler.unregister(signal.SIGUSR1), faulthandler.unregister(signal.SIGUSR1)); sender(); print(got)
    faulthandler.register(signal.SIGUSR1, out, False, True); sender(); sender(); print(got); faulthandler.unregister(signal.SIGUSR1); out.seek(0); print(clean(out.read().decode()))
stop.set(); t.join()
# the watchdog
for text in (0.05, 0.0500001):
    with report() as out:
        def slow(): time.sleep(0.4)
        faulthandler.dump_traceback_later(text, file=out); slow(); faulthandler.cancel_dump_traceback_later(); out.seek(0); print(clean(out.read().decode()))
with report() as out:
    faulthandler.dump_traceback_later(0.05, True, out); time.sleep(0.5); faulthandler.cancel_dump_traceback_later(); out.seek(0); n = out.read().count(b"Timeout (0:00:00.050000)!\n"); print(n >= 2); time.sleep(0.1); out.seek(0); print(out.read().count(b"Timeout") == n)
    out.seek(0); out.truncate(); faulthandler.dump_traceback_later(3700, file=out); faulthandler.dump_traceback_later(0.02, file=out); time.sleep(0.2); out.seek(0); print(out.read().count(b"Timeout (0:00:00.020000)!")); faulthandler.cancel_dump_traceback_later(); faulthandler.cancel_dump_traceback_later()


def child(action):
    """What a child process writes and how it ends."""
    with report() as out:
        sys.stdout.flush(); pid = os.fork()
        if not pid:
            action(out); os._exit(9)
        code = os.waitpid(pid, 0)[1]; out.seek(0); text = clean(out.read().decode()); print(signal.Signals(os.WTERMSIG(code)).name if os.WIFSIGNALED(code) else os.WEXITSTATUS(code)); print(re.sub(r"(C stack trace \(most recent call first\):\n).*", r"\1", text, flags=re.S))


def segfault(out): faulthandler.enable(out, c_stack=False); print(faulthandler.is_enabled()) if 0 else None; faulthandler._sigsegv()
def aborted(out): faulthandler.enable(out, all_threads=False); os.abort()
def division(out): faulthandler.enable(out, False, False); faulthandler._sigfpe()
def killed(out): faulthandler.enable(out, c_stack=False); os.kill(os.getpid(), signal.SIGBUS); time.sleep(5)
def illegal(out): faulthandler.enable(2, c_stack=False); faulthandler.enable(out, c_stack=False); signal.raise_signal(signal.SIGILL)
def disabled(out): faulthandler.enable(out); print(faulthandler.disable(), file=sys.stderr) if 0 else faulthandler.disable(); faulthandler._sigabrt()
def leaves(out): faulthandler.dump_traceback_later(0.05, exit=True, file=out); time.sleep(5)


for action in (segfault, aborted, division, killed, illegal, disabled, leaves): child(action)
print(faulthandler.enable(1), faulthandler.is_enabled(), faulthandler.disable(), faulthandler.is_enabled(), faulthandler.disable()); sys.stdout.flush()
os.remove(os.path.join(folder, "report")); os.rmdir(folder)

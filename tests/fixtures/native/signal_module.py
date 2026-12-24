"""signal: names, enums, handlers, masks, timers, waits, threads, errors."""
import os, signal, sys, threading, time, _signal


def r(f, *a, **k):
    try: print(repr(f(*a, **k)))
    except BaseException as e: print(type(e).__name__, e, getattr(e, "errno", None))


print(sorted(n for n in dir(signal) if not n.startswith("_"))); print(sorted(n for n in dir(_signal) if not n.startswith("_")))
print([(m.name, m.value) for m in signal.Signals]); print(list(signal.Handlers), list(signal.Sigmasks)); print(repr(signal.SIGINT), signal.SIGINT, f"{signal.SIGTERM}", signal.SIG_DFL, repr(signal.SIG_BLOCK), type(signal.SIGHUP), signal.Signals["SIGKILL"], signal.Signals(9) is signal.SIGKILL, signal.SIGINT == 2, signal.Signals.__module__, signal.Signals.__doc__)
r(signal.Signals, 99); print(signal.ItimerError, signal.ItimerError.__mro__, signal.NSIG, sorted(signal.valid_signals())[:3], type(sorted(signal.valid_signals())[0]))
print([signal.strsignal(n) for n in range(1, signal.NSIG)]); print(signal.signal.__doc__, signal.getsignal.__name__, signal.sigwait.__doc__, signal.__doc__, _signal.__doc__)
print(signal.getsignal(signal.SIGINT) is signal.default_int_handler, signal.getsignal(signal.SIGPIPE), repr(signal.getsignal(signal.SIGXFSZ)), signal.getsignal(signal.SIGTERM), signal.getsignal(int(signal.SIGUSR1)))
seen = []


def note(number, frame): seen.append((number, type(number).__name__, frame.f_code.co_name if frame else None))


def caller():
    signal.raise_signal(signal.SIGUSR1); return len(seen)


print(repr(signal.signal(signal.SIGUSR1, note)), signal.getsignal(signal.SIGUSR1) is note, caller(), [(n, t) for n, t, f in seen]); print(signal.signal(signal.SIGUSR1, signal.SIG_IGN) is note, repr(signal.getsignal(signal.SIGUSR1))); signal.raise_signal(signal.SIGUSR1); print(len(seen), repr(signal.signal(signal.SIGUSR1, note)))
os.kill(os.getpid(), signal.SIGUSR1); print(len(seen)); r(signal.default_int_handler, 2, None); r(signal.default_int_handler, "a", None)
try: signal.raise_signal(signal.SIGINT)
except KeyboardInterrupt as e: print("interrupted", repr(e))


def fail(number, frame): raise RuntimeError("from handler", number)


signal.signal(signal.SIGUSR2, fail); r(signal.raise_signal, signal.SIGUSR2)
for a in ((99, 1), (0, 0), (9, 0), (2, None), (2, "x"), (15, 1.5), (2, 7), ("a", 0), (1 << 40, 0), (1.5, 0)): r(signal.signal, *a)
for f, a in ((signal.getsignal, (0,)), (signal.getsignal, (99,)), (signal.getsignal, ("a",)), (signal.strsignal, (0,)), (signal.strsignal, (99,)), (signal.strsignal, ("a",)), (signal.raise_signal, (99,)), (signal.raise_signal, ("a",)), (signal.raise_signal, (0,)), (signal.siginterrupt, (99, 1)), (signal.siginterrupt, (2, "a")), (signal.siginterrupt, (signal.SIGUSR1, False)), (signal.siginterrupt, (signal.SIGUSR1, True)),
             (signal.siginterrupt, (9, True)), (signal.alarm, (-1,)), (signal.alarm, (1 << 40,)), (signal.alarm, ("a",)), (signal.alarm, (0,)), (signal.set_wakeup_fd, ("a",)), (signal.set_wakeup_fd, (99,)), (signal.set_wakeup_fd, (-1,))): r(f, *a)
# timers
for v in ("a", None, float("nan"), float("inf"), 1e300, 1 << 70, 1 << 62, -1, -0.5, b"a", 1e10): r(signal.setitimer, signal.ITIMER_REAL, v)
r(signal.setitimer, 9, 1); r(signal.getitimer, 9); r(signal.getitimer, "a"); r(signal.setitimer, 0, 1, "a"); print(signal.setitimer(0, 100, 50.25), [round(x, 1) for x in signal.getitimer(0)], [round(x, 1) for x in signal.setitimer(0, 0)], signal.getitimer(signal.ITIMER_REAL), signal.getitimer(signal.ITIMER_VIRTUAL), signal.getitimer(signal.ITIMER_PROF)); print(signal.alarm(100), signal.alarm(0) in (99, 100))
ticks = []; signal.signal(signal.SIGALRM, lambda n, f: ticks.append(n)); signal.setitimer(signal.ITIMER_REAL, 0.01, 0.01)
while len(ticks) < 3: signal.pause()
signal.setitimer(signal.ITIMER_REAL, 0); print(ticks[:3] == [14] * 3, type(ticks[0])); signal.signal(signal.SIGPROF, lambda n, f: ticks.append("cpu")); signal.setitimer(signal.ITIMER_PROF, 0.005)
while "cpu" not in ticks: sum(range(100))
signal.setitimer(signal.ITIMER_REAL, 0.02); start = time.monotonic(); time.sleep(0.1); print(time.monotonic() - start > 0.09, ticks.count(14) >= 4)
from fractions import Fraction
from decimal import Decimal
print(signal.setitimer(0, Fraction(7, 2)), [round(x, 1) for x in signal.setitimer(0, Decimal("2.5"))], [round(x, 1) for x in signal.setitimer(0, 0)])
# masks and waits
seen.clear(); old = signal.pthread_sigmask(signal.SIG_BLOCK, [signal.SIGUSR1, signal.SIGUSR2]); print(old, signal.pthread_sigmask(signal.SIG_BLOCK, []) == {signal.SIGUSR1, signal.SIGUSR2}); signal.raise_signal(signal.SIGUSR1); print(signal.sigpending(), seen); print(repr(signal.sigwait([signal.SIGUSR1, signal.SIGUSR2])), signal.sigpending(), seen)
signal.raise_signal(signal.SIGUSR1); print(sorted(signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGUSR1})), [(n, t) for n, t, f in seen], signal.pthread_sigmask(signal.SIG_SETMASK, ()), signal.pthread_sigmask(signal.SIG_BLOCK, ()))
for a in ((9, []), (1, [99]), (1, [0]), (1, 5), (1, ["a"]), (1, [1 << 40]), ("a", [])): r(signal.pthread_sigmask, *a)
r(signal.sigwait, [99]); r(signal.sigwait, 5)
# threads
main = threading.get_ident(); seen.clear(); box = []


def worker():
    for f, a in ((signal.signal, (signal.SIGUSR1, note)), (signal.set_wakeup_fd, (-1,))):
        try: f(*a)
        except ValueError as e: box.append(str(e))
    signal.pthread_kill(main, signal.SIGUSR1); signal.pthread_sigmask(signal.SIG_BLOCK, [signal.SIGUSR2]); ready.set(); box.append(signal.sigwait([signal.SIGUSR2]))


ready = threading.Event(); t = threading.Thread(target=worker); t.start(); ready.wait(); signal.pthread_kill(t.ident, signal.SIGUSR2); t.join(); time.sleep(0); print(box, [(n, k) for n, k, f in seen], signal.pthread_sigmask(signal.SIG_BLOCK, ()))
r(signal.pthread_kill, main, 0); r(signal.pthread_kill, main, 99); r(signal.pthread_kill, main, signal.SIGUSR1); r(signal.pthread_kill, "a", 1); print(len(seen))
# the wakeup descriptor
rd, wr = os.pipe(); r(signal.set_wakeup_fd, wr); os.set_blocking(wr, False); print(signal.set_wakeup_fd(wr), signal.set_wakeup_fd(wr, warn_on_full_buffer=False) == wr); signal.raise_signal(signal.SIGUSR1); print(os.read(rd, 10), signal.set_wakeup_fd(-1) == wr, signal.set_wakeup_fd(-1))
# a pipe without a reader is an error of the call
rd, wr = os.pipe(); os.close(rd); r(os.write, wr, b"x"); out = open(wr, "w"); r(print, "text", file=out, flush=True); r(out.close)
# a child ends by a signal; a system call begins again
child = os.fork()
if not child: signal.signal(signal.SIGTERM, signal.SIG_DFL); signal.pthread_kill(threading.get_ident(), signal.SIGTERM); os._exit(3)
code = os.waitpid(child, 0)[1]; print(os.WIFSIGNALED(code), signal.Signals(os.WTERMSIG(code)))
seen.clear(); a, b = os.pipe(); child = os.fork()
if not child: time.sleep(0.05); os.kill(os.getppid(), signal.SIGUSR1); time.sleep(0.05); os.write(b, b"late"); os._exit(0)
print(os.read(a, 4), len(seen)); os.waitpid(child, 0); signal.signal(signal.SIGUSR1, signal.default_int_handler); r(signal.raise_signal, signal.SIGUSR1); sys.stdout.flush()

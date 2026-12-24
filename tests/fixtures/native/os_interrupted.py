# Calls that a signal interrupts begin again (PEP 475).
import os, signal

seen = []
signal.signal(signal.SIGUSR1, lambda number, frame: seen.append(number == signal.SIGUSR1))
reader, writer = os.pipe()
script = "sleep 0.3; kill -USR1 %d; sleep 0.3" % os.getpid()
steps = [(os.POSIX_SPAWN_DUP2, writer, 1)]
pid = os.posix_spawn("/bin/sh", ["sh", "-c", script + "; echo late"], os.environ, file_actions=steps)
os.close(writer)
print(os.read(reader, 100), seen)
print(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]))

pid = os.posix_spawn("/bin/sh", ["sh", "-c", script], os.environ)
print(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), seen)


def refuse(number, frame):
    raise LookupError("the handler ends the call")


signal.signal(signal.SIGUSR1, refuse)
pid = os.posix_spawn("/bin/sh", ["sh", "-c", script], os.environ)
try:
    os.waitpid(pid, 0)
except LookupError as error:
    print(error)
print(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]))
os.close(reader)

# os.popen, spawn and exec, and pty.
import os, sys

os.environ["PATH"] = "/usr/bin:/bin"  # the test runs this without a PATH

with os.popen("echo hello; exit 3") as stream:
    print(stream.read(), end="")
stream = os.popen("cat > /dev/null", "w"); print(stream.write("text"), stream.close())
stream = os.popen("exit 3"); print(stream.read() == "", stream.close())
print(os.spawnlp(os.P_WAIT, "sh", "sh", "-c", "exit 4"), os.spawnv(os.P_WAIT, "/bin/sh", ["sh", "-c", "exit $VALUE"]), os.spawnve(os.P_WAIT, "/bin/sh", ["sh", "-c", "exit $VALUE"], {"VALUE": "6"}))
pid = os.spawnlpe(os.P_NOWAIT, "sh", "sh", "-c", "exit $VALUE", {"VALUE": "7", "PATH": os.environ["PATH"]}); print(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]))
sys.stdout.flush()
pid = os.fork()
if pid == 0:
    os.execlp("echo", "echo", "from exec", "two words")
print(os.waitpid(pid, 0)[1])
pid = os.fork()
if pid == 0:
    try:
        os.execvp("no such program at all", ["x"])
    except FileNotFoundError as error:
        os._exit(error.errno)
print(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]))
for call in (lambda: os.execv("/bin/sh", []), lambda: os.execv("/bin/sh", [""]), lambda: os.spawnv(os.P_WAIT, "/bin/sh", 5), lambda: os.popen("x", "rw"), lambda: os.popen(5)):
    try:
        call()
    except (ValueError, TypeError) as error:
        print(type(error).__name__, error)

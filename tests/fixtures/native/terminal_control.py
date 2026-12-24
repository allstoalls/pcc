"""termios, tty and pty over a pseudo-terminal."""
import os
import pty
import sys
import termios
import tty


def attempt(function, *arguments):
    try:
        print(function.__name__, str(arguments[1:])[:60], function(*arguments))
    except Exception as error:
        print(function.__name__, str(arguments[1:])[:60], type(error).__name__, error)


print({name: getattr(termios, name) for name in dir(termios) if isinstance(getattr(termios, name), int) and name[0] != "_"})
print(termios._POSIX_VDISABLE, termios.error, termios.error.__mro__[1], termios.error.__module__, termios.__doc__)
for name in dir(termios):
    if name[:2] == "tc":
        print(name, getattr(termios, name).__doc__)

controller, terminal = pty.openpty()
print(os.isatty(controller), os.isatty(terminal))
first = termios.tcgetattr(terminal)
print([type(value) for value in first], len(first[6]), first)
print(termios.tcsetattr(terminal, termios.TCSANOW, first), termios.tcgetattr(terminal) == first)
print(termios.tcflush(terminal, termios.TCIOFLUSH), termios.tcflow(terminal, termios.TCOON))
print(termios.tcgetwinsize(terminal), termios.tcsetwinsize(terminal, (30, 90)), termios.tcgetwinsize(terminal),
      os.get_terminal_size(terminal))

print(tty.setraw(terminal) == first, termios.tcgetattr(terminal)[:4], termios.tcgetattr(terminal)[6][termios.VMIN])
tty.setcbreak(terminal, termios.TCSANOW)
now = termios.tcgetattr(terminal)
print(now[3] & termios.ICANON, now[6][termios.VMIN], now[6][termios.VTIME])
now[6][termios.VMIN] = 3
print(termios.tcsetattr(terminal, termios.TCSADRAIN, now), termios.tcgetattr(terminal)[6][termios.VMIN])
print(termios.tcsetattr(terminal, termios.TCSAFLUSH, first), termios.tcgetattr(terminal) == first)

file = os.open(__file__ if os.path.exists(__file__) else "/dev/null", os.O_RDONLY)
for descriptor in (99, "x", file):
    attempt(termios.tcgetattr, descriptor)
characters = first[6]
for arguments in ((terminal, 0, 1), (terminal, 0, first[:6]), (terminal, 0, first[:6] + [5]),
                  (terminal, 0, first[:6] + [characters[:3]]), (terminal, 0, first[:6] + [["ab"] * termios.NCCS]),
                  (terminal, 0, ["x"] + first[1:]), (terminal, 0, [2 ** 70] + first[1:]), (terminal, 0, [-1] + first[1:]),
                  (terminal, 0, first[:4] + [12345, 9600, characters]), (terminal, 99, first), (terminal, "x", first),
                  (99, 0, first)):
    attempt(termios.tcsetattr, *arguments)
attempt(termios.tcgetwinsize, 99)
for size in (1, (1,), (1, "x"), (2 ** 40, 1), (70000, 1)):
    attempt(termios.tcsetwinsize, terminal, size)
attempt(termios.tcsetwinsize, 99, (1, 1))
attempt(termios.tcdrain, 99)
attempt(termios.tcdrain, file)

sys.stdout.flush()
pid, controller = pty.fork()
if pid == 0:
    print("child", os.isatty(0), flush=True)
    os.read(0, 10)  # macOS may drop what is unread when the child exits
    os._exit(3)
data = b""
while b"\n" not in data:
    data += os.read(controller, 100)
os.write(controller, b"\n")
try:
    while os.read(controller, 100):
        pass
except OSError:
    pass
print(data, os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]))

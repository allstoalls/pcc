"""Python signal handlers run on the main thread, between two operations."""

import signal
import subprocess
import sys

import pytest

from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime

pytestmark = pytest.mark.pcc_gate(unavailable="POSIX signals" if sys.platform == "win32" else None)


PROGRAM = '''
import os
import signal
import threading
import time

calls = []

def record(number, frame):
    calls.append((number, frame is not None))

print(signal.getsignal(signal.SIGUSR1) == signal.SIG_DFL,
      signal.getsignal(signal.SIGINT) is signal.default_int_handler)
print(signal.signal(signal.SIGUSR1, record) == signal.SIG_DFL,
      signal.getsignal(signal.SIGUSR1) is record)
signal.raise_signal(signal.SIGUSR1)
print("after raise_signal", len(calls), calls[0][0] == signal.SIGUSR1, calls[0][1])
os.kill(os.getpid(), signal.SIGUSR1)
print("after kill", len(calls))

signal.signal(signal.SIGUSR1, signal.SIG_IGN)
os.kill(os.getpid(), signal.SIGUSR1)
print("ignored", len(calls), signal.getsignal(signal.SIGUSR1) == signal.SIG_IGN)
signal.signal(signal.SIGUSR1, signal.SIG_DFL)

for bad in (0, signal.NSIG):
    try:
        signal.signal(bad, record)
    except ValueError as error:
        print(error)
try:
    signal.signal(signal.SIGUSR1, 5.5)
except TypeError as error:
    print(error)
try:
    signal.signal(signal.SIGKILL, record)
except OSError as error:
    print("SIGKILL", error.errno)

def elsewhere():
    try:
        signal.signal(signal.SIGUSR1, record)
    except ValueError as error:
        print(error)

thread = threading.Thread(target=elsewhere)
thread.start()
thread.join()

class Alarm(Exception):
    pass

def ring(number, frame):
    raise Alarm("rang")

signal.signal(signal.SIGALRM, ring)

# A loop that calls nothing.
turns = 0
signal.alarm(1)
try:
    while True:
        turns += 1
except Alarm as error:
    print("while loop", error, turns > 0)

signal.alarm(1)
try:
    for turns in range(10 ** 15):
        pass
except Alarm as error:
    print("for loop", error)

def descend(depth):
    if depth:
        descend(depth - 1)
        descend(depth - 1)

signal.alarm(1)
try:
    descend(200)
except Alarm as error:
    print("calls", error)

start = time.monotonic()
signal.alarm(1)
try:
    time.sleep(30)
except Alarm as error:
    print("sleep", error, time.monotonic() - start < 20)

# A handler that returns does not shorten the sleep.
signal.signal(signal.SIGALRM, record)
calls.clear()
start = time.monotonic()
signal.alarm(1)
time.sleep(1.5)
print("resumed sleep", len(calls), time.monotonic() - start >= 1.5)

signal.alarm(100)
print("alarm", 0 < signal.alarm(0) <= 100)

try:
    signal.raise_signal(signal.SIGINT)
except KeyboardInterrupt:
    print("KeyboardInterrupt")

# The exception a handler raises passes through finally and with blocks.
def interrupted():
    try:
        os.kill(os.getpid(), signal.SIGINT)
        print("not reached")
    finally:
        print("cleanup")

try:
    interrupted()
except KeyboardInterrupt:
    print("caught")

reader, writer = os.pipe()
os.set_blocking(writer, False)
print("wakeup", signal.set_wakeup_fd(writer))
signal.signal(signal.SIGUSR1, record)
signal.raise_signal(signal.SIGUSR1)
print(os.read(reader, 10) == bytes([signal.SIGUSR1]), signal.set_wakeup_fd(-1) == writer)
'''

EXPECTED = '''True True
True True
after raise_signal 1 True True
after kill 2
ignored 2 True
signal number out of range
signal number out of range
signal handler must be signal.SIG_IGN, signal.SIG_DFL, or a callable object
SIGKILL 22
signal only works in main thread of the main interpreter
while loop rang True
for loop rang
calls rang
sleep rang True
resumed sleep 1 True
alarm True
KeyboardInterrupt
cleanup
caught
wakeup -1
True True
'''


ASYNCIO_PROGRAM = '''
import asyncio
import os
import signal

async def added_handlers():
    loop = asyncio.get_running_loop()
    arrived = asyncio.Event()
    seen = []

    def on_signal(name):
        seen.append(name)
        arrived.set()

    loop.add_signal_handler(signal.SIGUSR1, on_signal, "usr1")
    os.kill(os.getpid(), signal.SIGUSR1)
    await asyncio.wait_for(arrived.wait(), 5)
    print(seen, loop.remove_signal_handler(signal.SIGUSR1),
          loop.remove_signal_handler(signal.SIGUSR1),
          signal.getsignal(signal.SIGUSR1) == signal.SIG_DFL)
    for sig, callback in ((signal.SIGKILL, on_signal), (signal.SIGUSR1, added_handlers), (999, on_signal)):
        try:
            loop.add_signal_handler(sig, callback)
        except (RuntimeError, TypeError, ValueError) as error:
            print(type(error).__name__, error)

asyncio.run(added_handlers())

async def interrupted():
    try:
        os.kill(os.getpid(), signal.SIGINT)
        await asyncio.sleep(30)
    except asyncio.CancelledError:
        print("main task cancelled")
        raise
    finally:
        print("cleanup")

try:
    asyncio.run(interrupted())
except KeyboardInterrupt:
    print("KeyboardInterrupt", signal.getsignal(signal.SIGINT) is signal.default_int_handler)

async def swallows():
    try:
        os.kill(os.getpid(), signal.SIGINT)
        await asyncio.sleep(30)
    except asyncio.CancelledError:
        return "finished"

print(asyncio.run(swallows()))
'''

ASYNCIO_EXPECTED = '''['usr1'] True False True
RuntimeError sig 9 cannot be caught
TypeError coroutines cannot be used with add_signal_handler()
ValueError invalid signal number 999
main task cancelled
cleanup
KeyboardInterrupt True
finished
'''


@pytest.mark.integration
@pytest.mark.parametrize("program, expected", [(PROGRAM, EXPECTED), (ASYNCIO_PROGRAM, ASYNCIO_EXPECTED)],
                         ids=["signal", "asyncio"])
def test_handlers_match_cpython(program, expected, tmp_path, python_program_compiler,
                                explicit_owned_runtime, capfd, request):
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(program, expected, tmp_path, python_program_compiler, mode, explicit_owned_runtime, capfd)


UNCAUGHT = '''
import signal

def serve():
    print("serving", flush=True)
    while True:
        pass

serve()
'''


def _default_interrupt():
    signal.signal(signal.SIGINT, signal.SIG_DFL)


@pytest.mark.integration
def test_an_uncaught_interrupt_ends_the_process_with_sigint(
        tmp_path, python_program_compiler, explicit_owned_runtime):
    compiler = python_program_compiler
    source, binary = tmp_path / "serve.py", tmp_path / "serve"
    source.write_text(UNCAUGHT)
    compiler(str(source), str(binary), backend="self", ir_scaffold_mode="on",
             runtime_archive=str(explicit_owned_runtime))
    for command in ([sys.executable, str(source)], [str(binary)]):
        # A job started in the background ignores SIGINT, and children inherit
        # that; the program must see the signal wherever the tests run.
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                   preexec_fn=_default_interrupt)
        try:
            assert process.stdout.readline() == "serving\n"
            process.send_signal(2)
            printed = process.communicate(timeout=20)[1]
        finally:
            process.kill()
            process.wait()
        assert process.returncode == -2, printed
        assert printed.rstrip().endswith("KeyboardInterrupt")
        assert "in serve" in printed

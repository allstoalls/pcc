"""Collections and forks while other threads wait in a file object's call.

A full or an empty pipe keeps a thread in the call until the main thread uses
the other end, which it does only after it has collected.
"""
import gc
import os
import signal
import sys
import tempfile
import threading
import time
import warnings

SIZE = 300000  # more than a pipe holds


def start(target, *arguments):
    thread = threading.Thread(target=target, args=arguments)
    thread.start()
    time.sleep(0.1)  # now it waits
    return thread


def drain(descriptor, size):
    received = 0
    while received < size:
        received += len(os.read(descriptor, 65536))
    return received


def collect():
    cycle = []
    cycle.append(cycle)
    del cycle
    return gc.collect() > 0


def fork():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        pid = os.fork()
    if pid == 0:
        with open(os.devnull, "w") as file:
            print("a file of the child", file=file)
        os._exit(7)
    return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])


def lines(file):
    for _ in range(SIZE // 100):
        print("x" * 99, file=file)


def one_text(file):
    file.write("x" * SIZE)
    file.flush()


def one_bytes(file):
    file.write(b"x" * SIZE)
    file.flush()


def closed_full(file):
    file.write(b"x" * SIZE)
    file.close()


def raw(file):
    done = 0
    while done < SIZE:
        done += file.write(b"x" * (SIZE - done))


def writes(name, write, mode, buffering, action):
    source, sink = os.pipe()
    file = open(sink, mode, buffering=buffering)
    thread = start(write, file)
    print(name, action.__name__, action(), drain(source, SIZE))
    thread.join()
    file.close()
    os.close(source)


def reads(name, read, mode, buffering, action):
    source, sink = os.pipe()
    file = open(source, mode, buffering=buffering)
    results = []
    thread = start(lambda: results.append(read(file)))
    done = action()
    os.write(sink, b"a line\nmore")
    os.close(sink)
    thread.join()
    print(name, action.__name__, done, results)
    file.close()


def into(file):
    data = bytearray(4)
    return file.readinto(data), data


def opens(mode, other_end, action):
    with tempfile.TemporaryDirectory() as directory:
        fifo = os.path.join(directory, "fifo")
        os.mkfifo(fifo)
        files = []
        thread = start(lambda: files.append(open(fifo, mode)))
        done = action()
        descriptor = os.open(fifo, other_end)
        thread.join()
        print("open", mode, action.__name__, done, files[0].mode, files[0].closed)
        files[0].close()
        os.close(descriptor)


def standard_error(action):
    def fails():
        raise ValueError("z" * SIZE)

    source, sink = os.pipe()
    saved = os.dup(2)
    os.dup2(sink, 2)
    try:
        thread = start(fails)
        done = action()
        size = drain(source, SIZE)
        thread.join()
    finally:
        os.dup2(saved, 2)
    print("traceback", action.__name__, done, size >= SIZE)
    for descriptor in (source, sink, saved):
        os.close(descriptor)


def standard_output(name, write, action):
    source, sink = os.pipe()
    saved = os.dup(1)
    sys.stdout.flush()
    os.dup2(sink, 1)
    try:
        thread = start(write)
        done = action()
        size = drain(source, SIZE)
        thread.join()
    finally:
        os.dup2(saved, 1)
    print(name, action.__name__, done, size)
    for descriptor in (source, sink, saved):
        os.close(descriptor)


def printed():
    for _ in range(SIZE // 100):
        print("y" * 99)
    sys.stdout.flush()


def written():
    for _ in range(SIZE // 100):
        sys.stdout.write("y" * 99 + "\n")
    sys.stdout.flush()


signal.alarm(100)
sys.stdout.reconfigure(line_buffering=True)
for action in (collect, fork):
    writes("lines", lines, "w", 1, action)
    writes("text", one_text, "w", -1, action)
    writes("bytes", one_bytes, "wb", -1, action)
    writes("close", closed_full, "wb", SIZE + 1, action)
    writes("raw", raw, "wb", 0, action)
    reads("readline", lambda file: file.readline(), "r", -1, action)
    reads("read", lambda file: file.read(), "r", -1, action)
    reads("lines", list, "r", 1, action)
    reads("bytes", lambda file: file.read(), "rb", -1, action)
    reads("some bytes", lambda file: file.read(3), "rb", -1, action)
    reads("one read", lambda file: file.read1(100), "rb", -1, action)
    reads("raw", lambda file: file.read(100), "rb", 0, action)
    reads("into", into, "rb", -1, action)
    opens("r", os.O_WRONLY, action)
    opens("wb", os.O_RDONLY, action)
    standard_error(action)
    standard_output("print", printed, action)
    standard_output("sys.stdout", written, action)

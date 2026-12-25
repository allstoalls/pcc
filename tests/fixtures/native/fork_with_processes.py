"""More processes by fork once a Queue and a Pool have threads in this one."""
import multiprocessing
import os
import subprocess
import sys
import threading
import warnings

context = multiprocessing.get_context("fork")


def square(number):
    return number * number


def answer(questions, answers, lock, total):
    for question in iter(questions.get, None):
        with lock:
            total.value += question
        answers.put((question, square(question)))


def main():
    questions, answers, lock, total = context.Queue(), context.Queue(), context.Lock(), context.Value("i", 0)
    first = context.Process(target=answer, args=(questions, answers, lock, total))
    first.start()
    for number in range(5):
        questions.put(number)
    print(sorted(answers.get(timeout=60) for _ in range(5)))
    # The queue's feeder is a thread of this process now.
    more = [context.Process(target=answer, args=(questions, answers, lock, total)) for _ in range(2)]
    for process in more:
        process.start()
    for number in range(5, 15):
        questions.put(number)
    print(sorted(answers.get(timeout=60) for _ in range(10)))
    for _ in range(3):
        questions.put(None)
    for process in [first, *more]:
        process.join(60)
    print([process.exitcode for process in [first, *more]], total.value)
    with context.Pool(2) as pool:
        print(pool.map(square, range(10)))
        beside = context.Process(target=answers.put, args=("beside a pool",))
        beside.start()
        print(answers.get(timeout=60))
        beside.join(60)
        with context.Pool(2) as other:
            print(other.apply(square, (12,)), pool.apply(square, (13,)))
        print(beside.exitcode)
    release = threading.Event()
    thread = threading.Thread(target=release.wait)
    thread.start()
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always")
        done = subprocess.run(["/bin/sh", "-c", "exit 5"], preexec_fn=lambda: os.write(1, b"in the child\n"))
    print(done.returncode, len(seen))
    release.set()
    thread.join()


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)  # before what a child writes
    main()

# Virtual threads

`pcc.virtual_thread` is a pcc extension: compiled programs can use it, CPython
cannot. A virtual thread runs an ordinary function. While it waits for a timer,
a lock, an event, a channel or a socket, the OS thread that ran it runs other
virtual threads.

## Scopes

```python
import pcc.virtual_thread as vt


def fetch(name: str) -> str:
    vt.sleep_current(20)
    return name.upper()


with vt.scope(timeout=5) as s:
    first = s.spawn(fetch, "first")
    second = s.spawn(fetch, "second")

print(first.result(), second.result())
```

`s.spawn(function, *arguments)` starts a virtual thread and returns its task.
`task.result()` waits for the task and returns its value or raises its error. It
works in the block and after it.

The block ends only when every task has ended, in one of three ways:

- All tasks finish. The program continues after the block.
- A task or the block itself raises. The other tasks are cancelled, their
  cleanup runs to its end, and the block raises that first error. Errors that
  follow it are named in its notes.
- `timeout` seconds pass while tasks are running. They are cancelled in the same
  way, and the block raises `TimeoutError`. The limit applies to the tasks: code
  in the block itself is not interrupted.

`result()` of a cancelled task raises `RuntimeError`.

A scope works in the main program, in any OS thread and in a virtual thread, so
a task can open its own. Cancelling such a task ends its inner tasks first. The
tasks run on several OS threads at once and need the usual locks for shared
data.

Write the call in the `with` statement itself, through a name that only its
import binds. The compiler rejects `s = vt.scope()`, and a scope in a generator
or an `async def` function.

## Cancellation

A cancelled virtual thread gets `GeneratorExit` at the call where it waits, or
at the next one if it is running. It is raised once. `finally` blocks and `with`
statements then run as usual and may wait themselves, for example to send a
last message or to join a helper. A thread that never waits is not interrupted.

## Which calls can wait

A function that waits is compiled so that it can be suspended, and so are its
callers. pcc finds them at compile time, from the names of the called functions.
In a virtual thread, a call through a value can wait only as
`vt.call(function, *arguments)`:

```python
def retry(function, *arguments):
    try:
        return vt.call(function, *arguments)
    except OSError:
        vt.sleep_current(100)
        return vt.call(function, *arguments)
```

A plain `function(*arguments)` in its place raises `RuntimeError` when the
function has to wait. The same holds for `task.result()` of an unfinished task in
a function that has no scope of its own; write `vt.call(task.result)` there.
`s.spawn` and calls outside virtual threads have no such limit.

A generator can wait. The function that steps it with `for`, `next`,
`yield from` or a comprehension then waits with it, and the other virtual
threads run:

```python
def lines(connection):
    while True:
        data = vt.tcp_recv(connection, 4096)
        if not data:
            return
        yield data


def copy(source, out):
    for data in lines(source):
        out.append(data)
```

A function that only steps an iterator it was given cannot be suspended. There,
write `vt.call(next, iterator)`; a plain `next(iterator)` or a loop raises
`RuntimeError` when the generator has to wait. So do built-in functions that
consume an iterator, such as `list(iterator)`, and `with` for a generator under
`contextlib.contextmanager`. While a generator waits it is running: another
virtual thread that steps it gets `ValueError`.

`time.sleep` blocks its OS thread; use `vt.sleep_current(milliseconds)`.

## asyncio on virtual threads

`vt.event_loop` is a pcc extension, too. It makes an asyncio event loop that
runs in a virtual thread:

```python
import asyncio
import pcc.virtual_thread as vt


def lookup(name: str) -> str:
    vt.sleep_current(20)
    return name.upper()


async def main() -> None:
    async with asyncio.timeout(5):
        print(await asyncio.gather(asyncio.to_thread(lookup, "first"),
                                   asyncio.to_thread(lookup, "second")))


asyncio.run(main(), loop_factory=vt.event_loop)
```

`asyncio.Runner(loop_factory=vt.event_loop)` takes it as well. A program that
does not name `vt.event_loop` gets asyncio's ordinary loop, which blocks its OS
thread while it waits.

- One virtual thread runs the loop, so its callbacks still never run at the same
  time. While the loop waits for sockets or timers, the OS thread runs other
  virtual threads. Any number of loops and virtual threads share the OS threads.
- `asyncio.run` in an ordinary thread waits for the loop's end. In a virtual
  thread the loop runs there, and only that virtual thread waits.
- `asyncio.to_thread(function)` and `loop.run_in_executor(None, function)` start
  a virtual thread for each function. It may wait with `vt.sleep_current`,
  `vt.tcp_recv` or `vt.join`. A function that blocks its OS thread, such as
  `time.sleep`, takes that thread away from the others.
- In a virtual thread, `asyncio.run_coroutine_threadsafe(coroutine, loop)`
  returns a future whose `result()` makes only that virtual thread wait.
- The running loop, the current task and the current `contextvars` context belong
  to the virtual thread, whichever OS thread it runs on.
- Cancelling a virtual thread that runs a loop ends the loop with
  `GeneratorExit`. `asyncio.run` then cancels the loop's tasks and waits for
  them. Control-C and `loop.add_signal_handler` work when the main thread called
  `asyncio.run`.

Name the function where you use it. The compiler recognizes `asyncio.run(...,
loop_factory=vt.event_loop)`, `with asyncio.Runner(loop_factory=vt.event_loop)`
and `result()` in a function that calls `asyncio.run_coroutine_threadsafe`.
Everywhere else a virtual thread runs a loop with
`vt.call(loop.run_until_complete, main())`, where `loop` is `vt.event_loop()`.

On Windows the loop cannot wait for its sockets in a way that frees the OS
thread. It looks after them every 1 to 8 milliseconds instead, so a message can
be noticed that much later.

## Lower-level functions

Scopes use the same scheduler as these functions, and a program can mix both.

| Function | Purpose |
| --- | --- |
| `vt.spawn(function, *arguments)` | Start a virtual thread that no block waits for, and return its handle. `function` must be a compiled function's name |
| `vt.join(handle)` | Wait in a virtual thread for another one; return its value or raise its error |
| `vt.cancel(handle)` | Request cancellation; false if the thread has ended or was already cancelled |
| `vt.outcome(handle)` | `OUTCOME_PENDING`, `OUTCOME_RETURNED`, `OUTCOME_RAISED` or `OUTCOME_CANCELLED`, without waiting |
| `vt.result(handle)`, `vt.exception(handle)` | The value or the error of a thread that has ended, `None` if it has none. `vt.result` does not raise the error |
| `vt.run(threads, steps)` | Run ready virtual threads on that many OS threads until none is left or the steps are used up |
| `vt.carrier_pool_start(threads)`, `vt.carrier_pool_stop()` | Keep OS threads running virtual threads in the background |

Virtual threads started with `vt.spawn` run only while something drives the
scheduler: `vt.run`, a pool, or a scope that an ordinary thread is in. Such a
scope runs a pool while it is open, unless one is running already. Meanwhile
`vt.run` returns -1.

[Virtual-thread fd waits](virtual-thread-io.md) describes waiting for file
descriptors.

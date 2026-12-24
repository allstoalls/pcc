# sys.settrace, sys.setprofile, sys.monitoring and f_lineno for source that
# exec() runs. The compiled program itself has no events.
import sys
import threading
import warnings

SOURCE = '''
class Manager:
    def __enter__(self):
        return self
    def __exit__(self, kind, error, traceback):
        return kind is KeyError

def numbers(count):
    try:
        for index in range(count):
            yield index
    finally:
        log.append("closed")

def work(limit):
    total = 0
    for value in numbers(limit):
        if value == 1:
            continue
        total += (value and
                  value * 2)
    while total > 2: total -= 1
    items = [item for item in range(3)
             if item]
    try:
        with Manager() as manager:
            raise KeyError(total)
        with Manager(): raise ValueError(total)
    except ValueError as error:
        total = items
    else:
        pass
    finally:
        len(total)
    match total:
        case [first, _]:
            return first
        case _:
            pass

async def waits():
    return 1

async def main():
    return await waits() + 1

log = []
work(3)
try:
    main().send(None)
except StopIteration as stop:
    log.append(stop.value)
'''


def shown(value):
    if isinstance(value, tuple) and len(value) == 3 and isinstance(value[1], BaseException):
        return value[0].__name__, str(value[1])
    if isinstance(value, (int, str, list, type(None))):
        return value
    return getattr(value, "__name__", type(value).__name__)


events = []


def tracer(frame, event, arg):
    if frame.f_code.co_filename == "<source>":
        events.append((event, frame.f_code.co_name, frame.f_lineno, shown(arg)))
        return tracer


code = compile(SOURCE, "<source>", "exec")
for name in ("settrace", "setprofile"):
    events.clear()
    getattr(sys, name)
    if name == "settrace":
        sys.settrace(tracer)
        print(sys.gettrace() is tracer, sys.getprofile())
    else:
        sys.setprofile(tracer)
        print(sys.getprofile() is tracer, sys.gettrace())
    try:
        exec(code, {"__name__": "source"})
    finally:
        sys.settrace(None)
        sys.setprofile(None)
    print(name, sys.gettrace(), sys.getprofile())
    for event in events:
        print("  ", *event)

# A local function that asks for no lines, or for instructions, and errors of
# the trace function.


def calls_only(frame, event, arg):
    if frame.f_code.co_filename != "<source>":
        return None
    frame.f_trace_lines = False
    events.append((event, frame.f_code.co_name, frame.f_trace_lines))
    return calls_only


def with_opcodes(frame, event, arg):
    if frame.f_code.co_filename != "<source>":
        return None
    frame.f_trace_opcodes = True
    if event == "opcode":
        seen.add(frame.f_code.co_name)
    return with_opcodes


def fails(frame, event, arg):
    if frame.f_code.co_filename == "<source>" and frame.f_code.co_name == "numbers":
        raise RuntimeError("no more")
    return fails


events.clear()
sys.settrace(calls_only)
exec(code, {})
sys.settrace(None)
print(events)
seen = set()
sys.settrace(with_opcodes)
exec(code, {})
sys.settrace(None)
print(sorted(seen))
sys.settrace(fails)
try:
    exec(code, {})
except RuntimeError as error:
    print("trace function", error, sys.gettrace())
sys.settrace(None)

# f_lineno: jumps of a debugger.

JUMPS = '''
def jumps(log):
    for index in range(2):
        log.append(("loop", index))
    try:
        log.append("try")
        raise KeyError
    except KeyError:
        log.append("handler")
    log.append("end")
    with open(log) as file:
        log.append("with")
    return log
'''


def jump(first, target, event="line"):
    def tracer(frame, happened, arg):
        if frame.f_code.co_name != "jumps":
            return None
        if frame.f_lineno == first and happened == event and not done:
            done.append(True)
            frame.f_lineno = target
        return tracer

    done = []
    names = {}
    exec(compile(JUMPS, "<jumps>", "exec"), names)
    log = []
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        sys.settrace(tracer)
        try:
            names["jumps"](log)
        except Exception as error:
            log.append(type(error).__name__ + ": " + str(error))
        finally:
            sys.settrace(None)
    print(first, target, *log, *(warning.message for warning in caught))


jump(4, 10)
jump(9, 13)
jump(9, 6)
jump(9, 10)
jump(10, 4)
jump(10, 9)
jump(10, 12)
jump(6, 99)
jump(6, 1)
jump(6, "x")
jump(2, 4, "call")
jump(13, 4, "return")
jump(7, 10, "exception")
try:
    exec("import sys\nsys._getframe().f_lineno = 1")
except ValueError as error:
    print(error)

# sys.monitoring.

monitoring = sys.monitoring
names = [name for name in dir(monitoring.events)
         if name.isupper() and name not in ("NO_EVENTS", "INSTRUCTION", "BRANCH", "STOP_ITERATION")]
monitoring.use_tool_id(monitoring.PROFILER_ID, "test")
found = []


def callback_for(name):
    def callback(code, *args):
        if code.co_filename != "<source>":
            return monitoring.DISABLE if name == "LINE" else None
        if name in ("JUMP", "BRANCH_LEFT", "BRANCH_RIGHT"):
            # Where a branch without a jump goes on depends on the instructions.
            args = [line for offset in (args[:1] if name == "BRANCH_LEFT" else args)
                    for start, end, line in code.co_lines() if start <= offset < end]
        elif name != "LINE":
            args = [shown(arg) for arg in args[1:]]
        found.append((name, code.co_name, *args))
    return callback


wanted = 0
for name in names:
    event = getattr(monitoring.events, name)
    wanted |= event
    print(name, monitoring.register_callback(monitoring.PROFILER_ID, event, callback_for(name)))
monitoring.set_events(monitoring.PROFILER_ID, wanted)
exec(code, {"__name__": "source"})
monitoring.set_events(monitoring.PROFILER_ID, 0)
for item in found:
    if "object object" not in repr(item):
        print("  ", *[type(part).__name__ if type(part) is object else part for part in item])

space = {}
exec("def loops():\n    for index in range(5):\n        pass\n", space)
loops = space["loops"]
count = []


def once(code, line):
    count.append(line)
    return monitoring.DISABLE


monitoring.register_callback(monitoring.PROFILER_ID, monitoring.events.LINE, once)
monitoring.set_local_events(monitoring.PROFILER_ID, loops.__code__, monitoring.events.LINE)
print(monitoring.get_local_events(monitoring.PROFILER_ID, loops.__code__) == monitoring.events.LINE)
loops()
loops()
print(count)
monitoring.restart_events()
loops()
print(count)
monitoring.free_tool_id(monitoring.PROFILER_ID)
loops()
print(count, monitoring.get_tool(monitoring.PROFILER_ID))

# Each thread has its own functions.
events.clear()
threading.settrace(tracer)
print(threading.gettrace() is tracer)
thread = threading.Thread(target=exec, args=(compile("x = 1\ny = 2", "<source>", "exec"), {}))
thread.start()
thread.join()
threading.settrace(None)
exec(compile("x = 1", "<source>", "exec"), {})
print(events)
print(sys.call_tracing(max, (1, 2)))

import sys
import traceback


def shown(error):
    entry = error.__traceback__
    found = []
    while entry is not None:
        code = entry.tb_frame.f_code
        if code.co_filename.startswith("<"):
            found.append((code.co_name, entry.tb_lineno, entry.tb_lasti >= 0))
        else:
            found.append(code.co_name)
        entry = entry.tb_next
    return found


names = {"shown": shown}


def compiled(call):
    return call()


names["compiled"] = compiled
exec(compile("""
class Own(ValueError):
    pass

def raises(kind):
    raise kind("text")

def passes(kind):
    raises(kind)

def through(kind):
    compiled(lambda: passes(kind))

def again(kind):
    try:
        through(kind)
    except Exception as error:
        raise error

def bare(kind):
    try:
        through(kind)
    except Exception:
        raise

def deep(n):
    if n:
        deep(n - 1)
    else:
        raise KeyError(n)
""", "<made>", "exec"), names)

for name in ("raises", "passes", "through", "again", "bare"):
    for kind in (KeyError, names["Own"]):
        try:
            names[name](kind)
        except Exception as error:
            print(name, kind.__name__, shown(error))
            print(error.__traceback__ is error.__traceback__)
try:
    names["deep"](300)
except KeyError as error:
    print(len(shown(error)), shown(error)[-2:])
    inner = error.__traceback__
    while inner.tb_next:
        inner = inner.tb_next
    depth = 0
    frame = inner.tb_frame
    while frame is not None and frame.f_code.co_name == "deep":
        depth += 1
        frame = frame.f_back
    print(depth, inner.tb_frame.f_locals)


# A traceback that nobody read before it is printed.
def printed(kind):
    try:
        names["again"](kind)
    except Exception:
        print(traceback.format_exc())


printed(KeyError)
printed(names["Own"])
exec(compile("""
def chained():
    try:
        raises(KeyError)
    except KeyError as error:
        raise RuntimeError("second") from error

def held():
    try:
        raises(KeyError)
    except KeyError as error:
        return error
""", "<more>", "exec"), names)
try:
    names["chained"]()
except RuntimeError:
    print(traceback.format_exc())
error = names["held"]()
kept = error.__traceback__
print(shown(error))
error.__traceback__ = None
print(shown(error))
try:
    raise error.with_traceback(kept)
except KeyError as same:
    print(shown(same))
try:
    raise names["held"]()
except KeyError as same:
    print(shown(same))

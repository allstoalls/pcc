"""``del`` of a name that an unpacking bound ends the object that it held."""


class Value:
    gone = 0
    def __del__(self): Value.gone += 1
def make(): return ("k", Value())
def exit_only():
    _, m = make()
def exit_loop():
    for _, m in [make(), make()]: pass
def delete():
    _, m = make()
    del m
def delete_loop():
    for _, m in [make(), make()]: del m
def rebind():
    _, m = make()
    m = 1
def again():
    _, m = make()
    _, m = make()
def maybe(flag):
    _, m = make()
    if flag: del m
def raising():
    _, m = make()
    raise ValueError
def del_then_raise():
    _, m = make()
    del m
    raise ValueError
def del_both():
    a, b = Value(), Value()
    del a, b
def swap():
    a, b = Value(), Value()
    a, b = b, a
    del a
def star():
    a, *b = make()
    del b
def nested():
    a, (b, c) = 1, make()
    del c
def ret():
    a, b = make()
    del a
    return b
def loop_del_rebind():
    for i in range(3):
        a, b = make()
        del b
        b = Value()
        del b
def parameter(b):
    a, b = make()
    del b
def closure():
    a, b = make()
    f = lambda: b
    del b
def tried():
    a, b = make()
    try:
        del b
        print(b)
    except UnboundLocalError as e: print("unbound")
def generator():
    a, b = make()
    yield 1
    del b
    yield 2
for f in (exit_only, exit_loop, delete, delete_loop, rebind, again, lambda: maybe(True), lambda: maybe(False), raising, del_then_raise, del_both, swap, star, nested, ret, loop_del_rebind,
          lambda: parameter(Value()), closure, tried, lambda: list(generator()), lambda: next(generator())):
    before = Value.gone
    try: f()
    except ValueError: pass
    print(f.__name__, Value.gone - before)

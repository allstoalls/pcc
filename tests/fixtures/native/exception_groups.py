import sys


def show(call, *args, **kwargs):
    try:
        value = call(*args, **kwargs)
        print(type(value).__name__, repr(value), "|", value)
    except BaseException as error:
        print("raised", type(error).__name__, "|", error)


class Mine(ExceptionGroup):
    def derive(self, excs):
        return Mine(self.message + "'", excs)


class Coded(ExceptionGroup):
    def __new__(cls, message, excs, code):
        self = ExceptionGroup.__new__(cls, message, excs)
        self.code = code
        return self

    def derive(self, excs):
        return Coded(self.message, excs, self.code)


class Indexed:
    def __getitem__(self, index):
        return (ValueError("first"), TypeError("second"))[index]


class Pretender:
    @property
    def __class__(self):
        return ValueError


class Reuse(ExceptionGroup):
    def derive(self, excs):
        return self.target

    @property
    def __cause__(self):
        raise AssertionError("split must read the actual exception chain")


def construct():
    one = ValueError(1)
    show(ExceptionGroup, "a", [one])
    show(ExceptionGroup, "a", (one, TypeError("t")))
    show(BaseExceptionGroup, "a", [one])
    show(BaseExceptionGroup, "a", [KeyboardInterrupt()])
    show(Mine, "m", [one])
    show(Coded, "m", [one], 7)
    for args in ((), ("a",), (1, [one]), ("a", 3), ("a", []), ("a", [3]), ("a", [one, ValueError]),
                 ("a", [KeyboardInterrupt()]), ("a", {one}), ("a", {0: one}), ("a", [one], 3)):
        show(ExceptionGroup, *args)
    show(Mine, "m", [SystemExit()])
    show(BaseExceptionGroup, "bad", [KeyboardInterrupt(), one, Pretender()])
    print(ExceptionGroup("a", Indexed()).exceptions)
    group = ExceptionGroup("g", [one])
    print(group.message, group.exceptions, group.args, isinstance(group, Exception), group.exceptions[0] is one)
    for name in ("message", "exceptions"):
        try:
            setattr(group, name, 1)
        except AttributeError as error:
            print(error)
    print([kind.__name__ for kind in Mine.__mro__], ExceptionGroup.__module__, BaseExceptionGroup.__name__)
    print(type(BaseExceptionGroup("a", [one])) is ExceptionGroup, issubclass(ExceptionGroup, Exception))


class Private(ExceptionGroup):
    def __setattr__(self, name, value):
        raise AssertionError("construction went through __setattr__")

    @property
    def exceptions(self):
        raise AssertionError("split went through a shadowing descriptor")


def private_members():
    first, second = ValueError("first"), KeyError("second")
    seq = [first, second]
    group = ExceptionGroup("original", seq)
    children = group.exceptions
    print("private members", group.__dict__, group.args[1] is seq)
    group._message, group._exceptions, group._shown = "discarded", (), "ignored"
    seq.clear()
    group.args = ("later",)
    print(group.message, group.exceptions is children, children[0] is first, repr(group))
    group = Private("secret", children)
    print(group, repr(group), group.__dict__)
    yes, no = group.split(ValueError)
    print(yes.message, yes.exceptions[0] is first, no.exceptions[0] is second)
    show(BaseExceptionGroup.__new__, KeyError, "bad", children)
    show(BaseExceptionGroup.__new__, 42, "bad", children)


def derived_state():
    one = ValueError(1)
    items = [one, TypeError(2)]
    group = Reuse("source", items)
    items[0] = OSError(3)
    print(group.args[1] is items, group.exceptions[0] is one)
    group.__init__("changed")
    print(group.args, group.message, group.exceptions[0] is one)
    target = ExceptionGroup("existing", [one])
    try:
        try:
            raise LookupError("old context")
        except LookupError:
            raise target from ValueError("old cause")
    except ExceptionGroup:
        saved = target.__traceback__
    group.target = target
    group.add_note("source note")
    part = group.subgroup(ValueError)
    print(part is target, part.__traceback__ is saved, part.__cause__, part.__context__,
          part.__suppress_context__, part.__notes__, part.__notes__ is group.__notes__)
    try:
        raise group from KeyError("new cause")
    except Reuse:
        part = group.subgroup(ValueError)
        print(part.__traceback__ is group.__traceback__, repr(part.__cause__))


def derived_arguments():
    first = KeyError(1)
    group = BaseExceptionGroup("source", [first, KeyboardInterrupt()])
    items = [first]
    result = group.derive(items)
    items.append(ValueError(2))
    print(type(result) is ExceptionGroup, result.args[1] is items, result.exceptions == (first,))
    print(type(group.derive((KeyboardInterrupt(),))) is BaseExceptionGroup)
    show(group.derive, [])
    show(group.derive, [42])
    calls = []
    def derive(children):
        calls.append(children)
        return BaseExceptionGroup("instance", children)
    group.derive = derive
    accepted, rejected = group.split((KeyError, ValueError))
    print(accepted.message, rejected.message, len(calls), calls[0][0] is first)


def select():
    tree = Mine("top", [ValueError(1), ExceptionGroup("in", [TypeError(2), ValueError(3)]), OSError(4)])
    tree.add_note("noted")
    for condition in (ValueError, (TypeError, OSError), KeyError, lambda exc: exc.args == (3,), Exception):
        match, rest = tree.split(condition)
        print(repr(match), "/", repr(rest), "/", repr(tree.subgroup(condition)))
        if match is not None:
            print(match.__notes__, match is tree)
    show(tree.split, 3)
    show(tree.split, (ValueError, 3))
    coded = Coded("c", [ValueError(1), TypeError(2)], 42)
    match, rest = coded.split(TypeError)
    print(type(match).__name__, match.code, rest.code, repr(match), coded.args[2])

    visited = []
    one = ValueError("one")
    child = Mine("keep", [one, TypeError("skip")])
    parent = Mine("outer", [one, child, KeyError("rest")])

    def choose(item):
        visited.append(type(item).__name__)
        return item is child or item is one

    accepted, other = parent.split(choose)
    print(visited, accepted.exceptions[0] is one, accepted.exceptions[1] is child,
          accepted.message, other.message)
    visited.clear()
    print(parent.subgroup(choose).exceptions[1] is child, visited)
    print(parent.split(KeyError)[0].exceptions[0] is other.exceptions[0])


class SplitPair(tuple):
    pass


class ReturnsPair(ExceptionGroup):
    def split(self, kind):
        if self.mode == 0:
            return SplitPair((self, None))
        if self.mode == 1:
            return (self,)
        return self, None, "extra"


def split_result():
    for i in range(3):
        group = ReturnsPair("override", [ValueError(1)])
        group.mode = i
        try:
            try:
                raise group
            except* ValueError as part:
                print(i, part is group, sys.exception() is part)
        except TypeError as exc:
            print(i, str(exc))


def star(error):
    log = []
    try:
        try:
            raise error
        except* ValueError as exc:
            log.append(("value", repr(exc), sys.exception() is exc))
        except* (TypeError, KeyError) as exc:
            log.append(("type", repr(exc)))
            if len(exc.exceptions) > 1:
                raise RuntimeError("from handler")
        except* OSError:
            log.append(("os", repr(sys.exception())))
            raise
        else:
            log.append("else")
        finally:
            log.append("finally")
    except BaseException as escaped:
        log.append(("escaped", repr(escaped), repr(escaped.__context__)))
    try:
        exc
    except NameError as missing:
        log.append(type(missing).__name__)
    log.append(repr(sys.exception()))
    return log


def nested():
    seen = []
    for number in range(3):
        try:
            try:
                raise ExceptionGroup("outer", [ValueError(number), TypeError(number)])
            except* ValueError as outer:
                try:
                    raise ExceptionGroup("inner", [KeyError(number), OSError(number)])
                except* KeyError as inner:
                    seen.append((repr(outer), repr(inner), repr(inner.__context__)))
                    if number == 1:
                        continue_after = number
                        raise LookupError(continue_after) from inner
        except ExceptionGroup as rest:
            seen.append((repr(rest), [type(item).__name__ for item in rest.exceptions]))
    return seen


def bad_types():
    for kind in (ExceptionGroup, 3, (ValueError, int)):
        try:
            try:
                raise ValueError(1)
            except* kind:
                print("unreachable")
        except TypeError as error:
            print(error, "|", repr(error.__context__))


construct()
private_members()
derived_state()
derived_arguments()
select()
split_result()
for error in (ValueError(1), OSError(5), ZeroDivisionError("z"), ExceptionGroup("g", [ValueError(1), ValueError(2)]),
              ExceptionGroup("g", [ValueError(1), TypeError(2), OSError(3)]),
              ExceptionGroup("g", [TypeError(1), ExceptionGroup("n", [KeyError(2), ValueError(3)]), LookupError(4)]),
              BaseExceptionGroup("b", [KeyboardInterrupt(), ValueError(1)]), KeyboardInterrupt()):
    for line in star(error):
        print(line)
for line in nested():
    print(line)
bad_types()
try:
    pass
except* ValueError:
    pass
else:
    print("module else")
try:
    raise ValueError("module")
except* ValueError as exc:
    print(repr(exc), sys.exception() is exc)
print("exc" in globals(), sys.exception())


# Generators, which pcc's exec does not run.
# Only the native port has the real layout marker on BaseExceptionGroup.
for other in (StopIteration, ImportError, OSError):
    try:
        type("Mixed", (ExceptionGroup, other), {})
    except TypeError as exc:
        print(other.__name__, str(exc))

def steps():
    try:
        yield "body"
        raise ExceptionGroup("g", [ValueError(1), TypeError(2)])
    except* ValueError as exc:
        yield repr(exc)
        yield repr(sys.exception())
    except* TypeError:
        got = yield repr(sys.exception())
        yield got


generator = steps()
print(next(generator), next(generator), next(generator), next(generator), generator.send("sent"), list(generator))

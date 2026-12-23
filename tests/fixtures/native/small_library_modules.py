import colorsys, getopt, graphlib, nturl2path, optparse, quopri, reprlib, sched


def show(call, *args, **kwargs):
    try:
        print(repr(call(*args, **kwargs)))
    except Exception as error:
        print(type(error).__name__, error)


def graphs():
    sorter = graphlib.TopologicalSorter({"d": {"b", "c"}, "b": {"a"}, "c": {"a"}})
    sorter.prepare()
    while sorter.is_active():
        ready = sorted(sorter.get_ready())
        print(ready)
        sorter.done(*ready)
    print(list(graphlib.TopologicalSorter({1: [2], 2: [3]}).static_order()))
    try:
        graphlib.TopologicalSorter({1: [2], 2: [1]}).prepare()
    except graphlib.CycleError as error:
        print(error.args[0], sorted(set(error.args[1])))
    fresh = graphlib.TopologicalSorter()
    fresh.add(1, 2)
    show(fresh.get_ready)
    fresh.prepare()
    show(fresh.add, 3)
    show(fresh.done, 1)


def options():
    show(getopt.getopt, ["-a", "-b", "x", "--long", "--with=1", "rest", "-c"], "ab:", ["long", "with="])
    show(getopt.gnu_getopt, ["-a", "rest", "-b", "x", "--wi", "2"], "ab:", ["long", "with="])
    for arguments in (["-z"], ["-b"], ["--nope"], ["--long=1"], ["--w"]):
        show(getopt.getopt, arguments, "ab:", ["long", "with=", "wide"])
    parser = optparse.OptionParser(prog="tool", usage="%prog [options] file", version="%prog 1.2",
                                   description="Does a thing to a file, " * 6)
    parser.add_option("-n", "--number", type="int", default=3, help="how many (default: %default)", metavar="N")
    parser.add_option("-v", action="store_true", dest="verbose", help="say more")
    parser.add_option("-c", "--choice", type="choice", choices=["x", "y"], action="append")
    parser.add_option("--level", action="count", dest="level", default=0)
    group = optparse.OptionGroup(parser, "Dangerous options", "Use these with care.")
    group.add_option("-g", nargs=2, type="float", help="two numbers")
    parser.add_option_group(group)
    values, rest = parser.parse_args(["-n", "5", "-v", "--choice=y", "-cx", "--level", "--level", "-g", "1", "2.5", "f1", "--", "-q"])
    print(values.number, values.verbose, values.choice, values.level, values.g, rest)
    print(parser.format_help())
    print(parser.get_version(), parser.get_usage())
    for bad in (["-n", "x"], ["-c", "z"], ["--nothing"], ["-g", "1"]):
        try:
            parser.parse_args(bad)
        except SystemExit as error:
            print("exit", error.code)


def shapes():
    limited = reprlib.Repr(maxlist=3, maxstring=12, maxdict=2, maxlong=15, maxother=12)
    for value in (list(range(9)), "a" * 40, {n: n for n in range(5)}, 10 ** 40, (1,), [[[[[[[1]]]]]]],
                  {3, 1, 2}, frozenset(), b"0123456789" * 3, range(5), [1, [2, "x" * 30]]):
        print(limited.repr(value))
    print(reprlib.repr("b" * 100))
    print(reprlib.Repr(indent=2).repr([1, {"a": (2, 3)}]))

    class Node:
        def __init__(self):
            self.next = self

        @reprlib.recursive_repr("<again>")
        def __repr__(self):
            return "Node(" + repr(self.next) + ")"

    print(Node())


def times():
    clock = [0]

    def wait(seconds):
        print("wait", seconds)
        clock[0] += seconds

    queue = sched.scheduler(lambda: clock[0], wait)
    log = []
    queue.enter(5, 1, log.append, ("late",))
    queue.enter(2, 2, log.append, ("second",))
    queue.enter(2, 1, log.append, argument=("first",))
    gone = queue.enterabs(3, 1, log.append, ("cancelled",))
    print(len(queue.queue), queue.empty(), gone.time, gone.priority)
    queue.cancel(gone)
    print(queue.run(blocking=False))
    queue.run()
    print(log, queue.empty(), clock[0])


def values():
    for color in ((0.2, 0.4, 0.6), (1.0, 0.0, 0.0), (0.5, 0.5, 0.5)):
        for name in ("yiq", "hls", "hsv"):
            changed = getattr(colorsys, "rgb_to_" + name)(*color)
            back = getattr(colorsys, name + "_to_rgb")(*changed)
            print(name, [round(part, 6) for part in changed], [round(part, 6) for part in back])
    data = "caf\u00e9 = tea\t\nend \n".encode() + b"x" * 90
    coded = quopri.encodestring(data)
    print(coded, quopri.decodestring(coded) == data, quopri.encodestring(b"a b_c", quotetabs=True))
    print(quopri.decodestring(b"a=20b=\nc=zz"))
    for url in ("///C|/foo/bar", "//host/share/a%20b", "/C:/x"):
        show(nturl2path.url2pathname, url)
    for path in ("C:\\a b\\c", "\\\\host\\share", "rel\\x"):
        show(nturl2path.pathname2url, path)


graphs()
options()
shapes()
times()
values()

import trace
t = trace.Trace(count=1, trace=0); print(type(t.results()).__name__, trace._modname("/a/b.py"))

# It counts source that exec() runs.
import linecache
SOURCE = "def double(x):\n    if x > 1:\n        return x * 2\n    return double(x + 1)\n\nfor i in range(3):\n    double(i)\n"
code = compile(SOURCE, "counted.py", "exec")
linecache.cache["counted.py"] = len(SOURCE), None, SOURCE.splitlines(True), "counted.py"
for options in {"trace": 0}, {"count": 0}, {"countfuncs": 1}, {"countcallers": 1}:
    t = trace.Trace(**options)
    names = {"__name__": "counted", "__file__": "counted.py"}
    t.runctx(code, names, names)
    results = t.results()
    print(options, sorted(results.counts.items()), sorted(results.calledfuncs), len(results.callers),
          sorted((caller[2], called[2]) for caller, called in results.callers if caller[0] == "counted.py"))

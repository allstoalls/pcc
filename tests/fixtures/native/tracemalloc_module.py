"""tracemalloc: states, sizes, tracebacks, snapshots, filters, differences."""
import gc, os, sys, tempfile, threading, tracemalloc


def r(f, *a, **k):
    try: print(repr(f(*a, **k)))
    except Exception as e: print(type(e).__name__, e)


print([n for n in dir(tracemalloc) if not n.startswith("_") and n not in ("Iterable", "Sequence", "fnmatch", "linecache", "os", "total_ordering", "pickle")])
print([getattr(tracemalloc, n).__doc__ for n in ("start", "stop", "is_tracing", "clear_traces", "get_traceback_limit", "get_traced_memory", "reset_peak", "get_tracemalloc_memory", "get_object_traceback", "take_snapshot")])
print(tracemalloc.is_tracing(), tracemalloc.get_traceback_limit(), tracemalloc.get_traced_memory(), tracemalloc.stop(), tracemalloc.clear_traces(), tracemalloc.reset_peak(), tracemalloc.get_object_traceback(object())); r(tracemalloc.take_snapshot)
for n in (0, -1, 65536, "a", 1.5, 1 << 40): r(tracemalloc.start, n)
print(tracemalloc.is_tracing()); before = [bytes(1000) for i in range(100)]


def make(count, size): return [bytes(size + i % 2) for i in range(count)]


tracemalloc.start(); print(tracemalloc.is_tracing(), tracemalloc.get_traceback_limit()); low = tracemalloc.get_traced_memory(); kept = make(1000, 5000); now, peak = tracemalloc.get_traced_memory(); print(5000000 <= now - low[0] < 5200000, peak >= now)
snap = tracemalloc.take_snapshot(); top = snap.statistics("lineno")[0]; line = top.traceback[0]; print(os.path.basename(line.filename) == os.path.basename(__file__), line.lineno, top.count in range(1000, 1003), 5000000 <= top.size < 5200000, str(line).endswith(f":{line.lineno}"), len(top.traceback), top.traceback.total_nframe)
del kept; gc.collect(); after, peak = tracemalloc.get_traced_memory(); print(after < now - 4500000, peak >= now); tracemalloc.reset_peak(); small, peak = tracemalloc.get_traced_memory(); print(peak < now - 4000000); print(tracemalloc.get_tracemalloc_memory() > 0)
del before; gc.collect(); print(tracemalloc.get_traced_memory()[0] >= 0); tracemalloc.start(5); print(tracemalloc.get_traceback_limit()); tracemalloc.stop(); print(tracemalloc.is_tracing(), tracemalloc.get_traced_memory(), tracemalloc.get_traceback_limit())


class Item:
    def __init__(self): self.data = bytearray(3000)


def build(): return Item()


def outer(): return build()


tracemalloc.start(25); item = outer(); tb = tracemalloc.get_object_traceback(item.data); print([f.lineno for f in tb], tb.total_nframe, len(tb), repr(tb[-1]).endswith(f"lineno={tb[-1].lineno}>"), tb == tracemalloc.get_object_traceback(item.data), hash(tb) == hash(tracemalloc.get_object_traceback(item.data)), tb[0] < tb[-1])
print([f.lineno for f in tracemalloc.get_object_traceback(item)], tracemalloc.get_object_traceback(None), tracemalloc.get_object_traceback(5), tracemalloc.get_object_traceback(Item))
print([text.strip() for text in tb.format() if not text.strip().startswith("File")], [text.strip() for text in tb.format(1, True) if not text.strip().startswith("File")], len(tb.format(-2)))
first = tracemalloc.take_snapshot(); print(first.traceback_limit); held = make(50, 100000); second = tracemalloc.take_snapshot(); diff = second.compare_to(first, "traceback")[0]; print([f.lineno for f in diff.traceback], diff.size_diff == diff.size, 50 <= diff.count_diff < 60, diff.size >= 5000000, str(diff).startswith(f"{__file__}:17: size="), diff.count == diff.count_diff)
old = first.compare_to(second, "lineno")[0]; print(old.size_diff < -5000000, -60 < old.count_diff <= -50, old.size, old.count)
only = second.filter_traces((tracemalloc.Filter(True, __file__), tracemalloc.Filter(False, __file__, 1))); print({f.filename for t in only.traces for f in t.traceback[-1:]} == {__file__} or len(only.traces)); print(len(second.filter_traces([tracemalloc.Filter(True, "nothing")]).traces), tracemalloc.Filter(True, __file__, 5, True).all_frames, len(second.filter_traces([tracemalloc.DomainFilter(True, 7)]).traces), len(second.filter_traces([tracemalloc.DomainFilter(False, 7)]).traces) == len(second.traces))
big = [t for t in second.traces if t.size >= 100000]; print(len(big), {t.domain for t in big}, big[0] == big[0], big[0].traceback[-1].lineno, str(big[0]).endswith("97.7 KiB"))
with tempfile.TemporaryDirectory() as folder:
    path = os.path.join(folder, "snap"); second.dump(path); again = tracemalloc.Snapshot.load(path); print(len(again.traces) == len(second.traces), again.traceback_limit, str(again.statistics("lineno", True)[0]) == str(second.statistics("lineno", True)[0]), [str(s) for s in again.statistics("filename")[:1]] == [str(s) for s in second.statistics("filename")[:1]])
r(second.statistics, "nothing"); r(second.statistics, "traceback", True); r(second.filter_traces, 5)
tracemalloc.clear_traces(); print(tracemalloc.get_traced_memory()[0] < 100000, tracemalloc.get_object_traceback(item.data), tracemalloc.is_tracing()); held = None
# growth in place, threads, dicts
grown = bytearray(); grown.extend(bytes(200000)); print(tracemalloc.get_object_traceback(grown) is not None, tracemalloc.get_traced_memory()[0] >= 200000); grown = None; print(tracemalloc.get_traced_memory()[0] < 200000); d = {}; start = tracemalloc.get_traced_memory()[0]
for i in range(10000): d[i] = i
print(tracemalloc.get_traced_memory()[0] - start > 160000); boxes = []


def worker(): boxes.append(make(100, 10000))


start = tracemalloc.get_traced_memory()[0]; threads = [threading.Thread(target=worker) for i in range(4)]; [t.start() for t in threads]; [t.join() for t in threads]; print(4000000 <= tracemalloc.get_traced_memory()[0] - start < 4400000); lines = [f.lineno for f in tracemalloc.get_object_traceback(boxes[0][5])]; print(lines[-2:]); boxes.clear(); gc.collect(); print(tracemalloc.get_traced_memory()[0] - start < 400000)
tracemalloc.stop(); print(tracemalloc.get_traced_memory(), tracemalloc.get_object_traceback(d)); r(tracemalloc.take_snapshot); sys.stdout.flush()

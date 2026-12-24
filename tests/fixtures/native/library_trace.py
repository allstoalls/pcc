import trace
t = trace.Trace(count=1, trace=0); print(type(t.results()).__name__, trace._modname("/a/b.py"))

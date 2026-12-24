import pstats, io
s = pstats.Stats(stream=io.StringIO()); print(s.total_calls, pstats.SortKey.TIME, pstats.func_std_string(("a", 1, "b")))

# gc's functions, their argument checks and the objects they report.
import gc
def attempt(f,*a,**k):
    try: return f(*a,**k)
    except Exception as e: return type(e).__name__+": "+str(e)
for args in ((5,),(-1,),("x",),(1,2),(2**70,),(True,),(1.5,)): r = attempt(gc.collect,*args); print(args, r if isinstance(r, str) else type(r))
print(type(attempt(gc.collect,generation=1)), attempt(gc.collect,g=1))
for args in ((None,),(3,),(-1,),("x",),(2**70,),(1.5,)): r=attempt(gc.get_objects,*args); print(args, r if isinstance(r,str) else type(r))
for args in ((),("x",),(1,2,3,4),(2**40,),(1.5,)): print(args, attempt(gc.set_threshold,*args), gc.get_threshold())
gc.set_threshold(700); print(gc.get_threshold()); gc.set_threshold(0,5); print(gc.get_threshold()); gc.set_threshold(100,10,10)
for args in ((),("x",),(2**40,),(1.5,)): print(args, attempt(gc.set_debug,*args))
print(gc.get_referents(), gc.get_referents([1,"a"],{"k":2}), gc.is_tracked([]), gc.is_tracked(1), gc.is_finalized([]))
print(attempt(gc.is_tracked), attempt(gc.freeze,1), attempt(gc.get_stats,1), attempt(gc.enable,1))
a=[1]; b=[a]; print(b in gc.get_referrers(a), len(gc.get_referrers()))
class F:
    def __del__(self): keep.append(self)
keep=[]; f=F(); f.me=f; del f; gc.collect(); print(len(keep), gc.is_finalized(keep[0]))
seen = []
gc.callbacks.append(lambda phase, info: seen.append((phase, sorted(info))))
gc.collect(1)
gc.callbacks.pop()
print(seen, gc.callbacks, gc.garbage, gc.get_debug(), gc.set_debug(gc.DEBUG_UNCOLLECTABLE), gc.get_debug())
gc.disable(); print(gc.isenabled()); gc.enable(); print(gc.isenabled())
print([sorted(one) for one in gc.get_stats()], gc.get_freeze_count(), type(gc.get_count()), len(gc.get_count()))
print(gc.collect.__module__, gc.collect.__doc__.split("\n")[0], gc.DEBUG_LEAK, gc.DEBUG_SAVEALL, gc.DEBUG_STATS)

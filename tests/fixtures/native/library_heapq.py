import heapq, random
random.seed(3); v = [random.randrange(100) for _ in range(30)]; h = v[:]; heapq.heapify(h); print(h)
heapq.heappush(h, -1); print(heapq.heappop(h), heapq.heappushpop(h, 50), heapq.heapreplace(h, 7), h)
print(heapq.nsmallest(4, v), heapq.nlargest(4, v), heapq.nsmallest(3, v, key=lambda x: -x), heapq.nlargest(1, v), heapq.nsmallest(100, v) == sorted(v), heapq.nlargest(0, v))
print(list(heapq.merge([1, 4], [2, 3], [])), list(heapq.merge([4, 1], [3, 2], reverse=True)), list(heapq.merge(["a", "ccc"], ["bb"], key=len)))
m = v[:]; heapq.heapify_max(m); heapq.heappush_max(m, 1000); print(heapq.heappop_max(m), heapq.heappushpop_max(m, 5), heapq.heapreplace_max(m, 6), m)
for bad in (lambda: heapq.heappop([]), lambda: heapq.heapify((1,)), lambda: heapq.heapify([1, "a"]), lambda: heapq.heapreplace([], 1), lambda: heapq.heappush(3, 1), lambda: heapq.nsmallest("a", v)):
    try: print(bad())
    except Exception as e: print(type(e).__name__, e)
print(heapq.__all__, heapq.__about__[:20] if hasattr(heapq, "__about__") else None)

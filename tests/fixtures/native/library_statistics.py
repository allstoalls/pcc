import statistics as st, random
from fractions import Fraction as F
from decimal import Decimal as D
r = random.Random(3); a = [10 + 3 * (r.random() + r.random() - r.random()) for _ in range(200)]; b = [2 * x + r.random() for x in a]
print(st.mean([1, 2, 3, 4, 4]), st.mean([-1.0, 2.5, 3.25, 5.75]), st.mean([F(3, 7), F(1, 21), F(5, 3)]), st.mean([D("0.5"), D("0.75"), D("0.625")]))
print(st.fmean(a), st.fmean([1, 2, 3], weights=[3, 2, 1]), st.geometric_mean([54, 24, 36]), st.harmonic_mean([40, 60]), st.harmonic_mean([40, 60], weights=[5, 30]))
print(st.median(a), st.median_low([1, 3, 5, 7]), st.median_high([1, 3, 5, 7]), st.median_grouped([1, 2, 2, 3, 4, 4, 4, 4, 4, 5]), st.mode("aabbb"), st.multimode("aabbbbccddddeeffffgg"))
print(st.pstdev(a), st.stdev(a), st.pvariance(a), st.variance(a), st.variance([D("27.5"), D("30.25"), D("30.25"), D("34.5"), D("41.75")]), st.pvariance([F(1, 4), F(5, 4), F(1, 2)]))
print([round(q, 12) for q in st.quantiles(a, n=10)], [round(q, 12) for q in st.quantiles(a, n=4, method="inclusive")])
print(st.covariance(a, b), st.correlation(a, b), st.correlation(a, b, method="ranked"), st.linear_regression(a, b), st.linear_regression(a, b, proportional=True))
n = st.NormalDist(100, 15); m = st.NormalDist.from_samples(a)
print(n, m, n.pdf(110), n.cdf(110), round(n.inv_cdf(0.9), 10), n + m, n - 5, n * 2, n / 3, -n, n == st.NormalDist(100, 15), hash(n) == hash(st.NormalDist(100, 15)), n.zscore(130), n.overlap(st.NormalDist(110, 15)), n.median, n.mode, n.variance, [round(q, 10) for q in n.quantiles(4)], len(n.samples(3, seed=5)))
f = st.kde([-2.1, -1.3, -0.4, 1.9, 5.1, 6.2], h=1.5); print([round(f(x), 12) for x in range(-3, 4)], round(st.kde([1, 2, 3], 1, "triangular", cumulative=True)(2), 12), len([st.kde_random([1, 2], 0.5, seed=8)() for _ in range(3)]))
for c in (lambda: st.mean([]), lambda: st.stdev([1]), lambda: st.mode([]), lambda: st.quantiles([1], n=0), lambda: st.NormalDist(0, -1), lambda: st.fmean([1, 2], weights=[1])):
    try: print(c())
    except (st.StatisticsError, ValueError) as e: print(type(e).__name__, e)

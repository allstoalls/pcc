"""Print results of NumPy's main areas. Compare the output of a pcc program with CPython's."""
import io
import pickle
import sys
import warnings
import numpy as np


def r(value, digits=10):
    return [round(float(v), digits) for v in np.ravel(value)]


def creation():
    print(np.arange(6).reshape(2, 3).tolist(), np.zeros((2, 2)).tolist(), np.eye(2).tolist())
    print(np.full(3, 7, dtype=np.int8).dtype, np.linspace(0, 1, 5).tolist(), np.logspace(0, 2, 3).tolist())
    print(np.array([[1, 2], [3, 4]], order="F").flags.f_contiguous, np.empty((0, 3)).shape)
    print(np.arange(10)[::-2].tolist(), np.array(3).item(), np.array([True, False]).sum())


def printing():
    print(np.arange(6).reshape(2, 3))
    print(repr(np.array([1.5, 2.25, np.nan, np.inf])), repr(np.array(["a", "bc"])))
    print(np.array([1 + 2j, 3.5]), np.float32(1.1), np.arange(2000))


def dtypes():
    print(np.dtype("i4"), np.dtype("f8").itemsize, np.result_type(np.int8, np.uint8), np.promote_types("i4", "f4"))
    d = np.dtype([("a", "i4"), ("b", "f8", (2,))])
    x = np.zeros(2, dtype=d)
    x["a"] = [5, 6]
    x[0]["b"][1] = 2.5
    print(d.names, x["a"].tolist(), x["b"].tolist(), x[1])
    print(np.array([1.7, -1.7]).astype(int).tolist(), np.int8(127).dtype, np.can_cast("i8", "i4"))
    print(np.finfo(np.float64).eps, np.iinfo(np.int16).max, np.finfo(np.float16).max)


def indexing():
    a = np.arange(24).reshape(2, 3, 4)
    print(a[1, :, 2].tolist(), a[..., 0].tolist(), a[a > 20].tolist(), a[[0, 1], [1, 2]].tolist())
    a[0, 1:, ::2] = -1
    print(a[0].tolist(), np.where(a < 0)[0].tolist(), np.nonzero(a[0] < 0)[1].tolist())
    print(np.take(a, [1, 5]).tolist(), np.ix_([0, 1], [2])[0].shape, a.T.shape, np.newaxis is None)
    try:
        a[5]
    except IndexError as error:
        print("IndexError", error)


def ufuncs():
    a = np.array([1.0, 4.0, 9.0])
    print(np.sqrt(a).tolist(), r(np.exp(a)), r(np.log(a)), r(np.arctan2(a, 2)), np.maximum(a, 5).tolist())
    print(np.add.reduce(a), np.multiply.accumulate(a).tolist(), np.add.outer(a, a[:2]).tolist())
    b = np.array([7, -7, 0])
    print((b // 2).tolist(), (b % 3).tolist(), (b ** 2).tolist(), (b << 1).tolist(), np.divmod(b, 2)[1].tolist())
    out = np.zeros(3)
    np.add(a, 1, out=out, where=[True, False, True])
    print(out.tolist(), np.add.at(out, [0, 0], 1), out.tolist())
    print(np.isnan([np.nan, 1.0]).tolist(), np.hypot(3, 4), np.gcd(12, 18), np.bitwise_count(255))
    f = np.frompyfunc(lambda x, y: x * 10 + y, 2, 1)
    print(f([1, 2], [3, 4]).tolist(), np.vectorize(lambda v: v + 0.5)([1, 2]).tolist())


def reductions():
    a = np.arange(12.0).reshape(3, 4)
    print(a.sum(axis=0).tolist(), a.mean(axis=1).tolist(), r(a.std()), r(a.var(axis=0)), a.max(), a.argmax())
    print(np.median(a), np.percentile(a, 25), r(np.quantile(a, [0.1, 0.9])), a.cumsum().tolist()[-1], np.ptp(a))
    print(np.any(a > 10), np.all(a > 10), np.count_nonzero(a), r(np.average([1, 2, 3], weights=[3, 2, 1])))
    print(np.nanmean([1, np.nan, 3]), np.nansum([1, np.nan]), r(np.corrcoef([1, 2, 3], [1, 2, 4])), r(np.cov([1, 2, 4])))


def sorting():
    a = np.array([5, 3, 9, 1, 7, 3, 2, 8, 6, 4])
    print(np.sort(a).tolist(), np.argsort(a, kind="stable").tolist(), np.unique(a).tolist())
    print([x.tolist() for x in np.unique(a, return_counts=True, return_index=True, return_inverse=True)])
    print(np.searchsorted([1, 3, 5], [2, 5]).tolist(), np.lexsort(([1, 0, 1], [2, 2, 1])).tolist())
    print(np.union1d([1, 2], [2, 3]).tolist(), np.intersect1d([1, 2], [2, 3]).tolist(), np.isin([1, 4], [4]).tolist())
    print(np.bincount([0, 1, 1, 3]).tolist(), np.histogram([1, 2, 2, 5], bins=3)[0].tolist(), np.digitize([1, 5], [0, 3]).tolist())
    print(np.unique(np.array(["b", "a", "b"])).tolist(), np.unique(np.array([1.5, 0.5, 1.5])).tolist())


def shapes():
    a = np.arange(6)
    print(np.concatenate([a, a]).shape, np.stack([a, a]).shape, np.vstack([a, a]).tolist(), np.hstack([a[:2], a[:1]]).tolist())
    print([x.tolist() for x in np.array_split(a, 4)], np.tile([1, 2], 2).tolist(), np.repeat([1, 2], 2).tolist())
    print(np.pad(a[:3], 1).tolist(), np.roll(a, 2).tolist(), np.flip(a).tolist(), np.rot90(np.eye(2)).tolist())
    print(np.broadcast_to(a[:2], (2, 2)).tolist(), np.squeeze(np.ones((1, 2, 1))).shape, np.moveaxis(np.ones((1, 2, 3)), 0, 2).shape)
    print(np.diff([1, 4, 9]).tolist(), np.gradient([1.0, 4.0, 9.0]).tolist(), np.convolve([1, 2], [1, 1]).tolist())
    print(np.insert(a, 1, 9).tolist(), np.delete(a, 0).tolist(), np.append(a[:1], 5).tolist(), np.interp(1.5, [1, 2], [3, 4]))


def linear():
    m = np.array([[4.0, 1.0], [2.0, 3.0]])
    print(r(np.linalg.det(m)), r(np.linalg.inv(m)), r(np.linalg.solve(m, [1.0, 2.0])), r(np.sort(np.linalg.eigvals(m))))
    q, u = np.linalg.qr(m)
    print(np.allclose(q @ u, m), r(np.linalg.svd(m, compute_uv=False)), r(np.linalg.norm(m)), np.linalg.matrix_rank(m))
    print(r(np.linalg.cholesky(np.array([[2.0, 1.0], [1.0, 2.0]]))), r(np.linalg.lstsq(m, np.array([1.0, 2.0]), rcond=None)[0]))
    print(np.einsum("ij,jk->ik", m, m).tolist(), np.dot(m, m).tolist(), np.tensordot(m, m), np.kron([1, 2], [1, 1]).tolist())
    print(np.linalg.matrix_power(m, 3).tolist(), np.trace(m), np.outer([1, 2], [3, 4]).tolist(), np.cross([1, 0, 0], [0, 1, 0]).tolist())
    try:
        np.linalg.inv(np.zeros((2, 2)))
    except np.linalg.LinAlgError as error:
        print("LinAlgError", error)


def fourier():
    a = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    print(r(np.abs(np.fft.fft(a))), r(np.fft.ifft(np.fft.fft(a)).real), r(np.fft.irfft(np.fft.rfft(a), 5)))
    print(r(np.abs(np.fft.fft2(np.eye(3)))), np.fft.fftfreq(4).tolist(), np.fft.fftshift([0, 1, 2]).tolist())


def errors():
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always")
        print((np.array([1.0, 0.0]) / 0).tolist(), np.log(np.array([-1.0])).tolist())
    print([(w.category.__name__, str(w.message)) for w in seen])
    with np.errstate(divide="raise"):
        try:
            np.array([1.0]) / np.array([0.0])
        except FloatingPointError as error:
            print("FloatingPointError", error)
    with np.errstate(all="ignore"):
        print((np.array([0.0]) / 0).tolist())
    for bad in (lambda: np.ones(2) + np.ones(3), lambda: np.array([1, 2]).reshape(3), lambda: np.array("a").astype(int),
                lambda: np.zeros(-1), lambda: np.dtype("nope")):
        try:
            bad()
        except Exception as error:
            print(type(error).__name__, error)


def text():
    a = np.array(["apple", "Bob", "c"])
    print(np.char.upper(a).tolist(), np.strings.str_len(a).tolist(), np.char.add(a, "!").tolist(), a.dtype, (a == "Bob").tolist())
    print(np.array([b"x", b"yz"]).dtype, np.char.find(a, "b").tolist(), np.array(["1", "2"]).astype(float).tolist())
    s = np.array(["long string value", "b"], dtype=np.dtypes.StringDType())
    print(s.tolist(), np.strings.upper(s).tolist(), np.sort(s).tolist())


def dates():
    d = np.array(["2024-01-31", "2024-03-01"], dtype="datetime64[D]")
    print(np.diff(d).tolist(), (d + np.timedelta64(1, "D")).astype(str).tolist(), d.astype("datetime64[M]").astype(str).tolist())
    print(np.busday_count("2024-01-01", "2024-02-01"), np.datetime64("2024-02-29T12:30") - np.datetime64("2024-02-29"))


def inputs():
    stream = io.BytesIO()
    np.save(stream, np.arange(4.0))
    stream.seek(0)
    print(np.load(stream).tolist())
    stream = io.BytesIO()
    np.savez(stream, a=np.arange(3), b=np.eye(2))
    stream.seek(0)
    archive = np.load(stream)
    print(sorted(archive.files), archive["b"].tolist())
    print(np.loadtxt(io.StringIO("1 2\n3 4")).tolist(), np.genfromtxt(io.StringIO("1,2\n3,"), delimiter=",").tolist())
    out = io.StringIO()
    np.savetxt(out, np.eye(2), fmt="%.1f")
    print(out.getvalue().split("\n"), np.frombuffer(b"\x01\x02", dtype=np.uint8).tolist(), np.fromstring("1 2", sep=" ").tolist())
    print(pickle.loads(pickle.dumps(np.arange(3))).tolist(), memoryview(np.arange(3, dtype=np.uint8)).tolist(), np.arange(2).tobytes())


def masked():
    m = np.ma.array([1, 2, 3], mask=[0, 1, 0])
    print(m, m.sum(), m.mean(), m.filled(-1).tolist(), np.ma.masked_greater([1, 5], 2).mask.tolist(), repr(m))


def polynomials():
    p = np.polynomial.Polynomial([1, 2, 3])
    print(p(2), p.deriv().coef.tolist(), r(np.sort(np.roots([1, -3, 2]))), np.poly1d([1, 2])(3), r(np.polyfit([0, 1, 2], [1, 3, 5], 1)))
    print(r(np.polynomial.chebyshev.chebval(0.5, [1, 2, 3])), p)


def randoms():
    g = np.random.default_rng(42)
    print(g.random(3).tolist(), g.integers(0, 100, 5).tolist(), g.normal(size=2).tolist(), g.permutation(5).tolist())
    print(g.choice([1, 2, 3], 4).tolist(), g.standard_exponential(2).tolist(), g.bit_generator.state["bit_generator"])
    old = np.random.RandomState(7)
    print(old.rand(2).tolist(), old.randint(0, 10, 4).tolist(), old.randn(2).tolist(), old.gamma(2.0, size=2).tolist())
    np.random.seed(3)
    print(np.random.random(2).tolist(), np.random.Generator(np.random.PCG64(1)).random(), np.random.Generator(np.random.SFC64(1)).random())


def iteration():
    print([int(x) for x in np.nditer(np.arange(4).reshape(2, 2))], list(np.ndenumerate(np.array([5, 6]))), list(np.ndindex(2, 2)))
    a = np.array([1, None, "x"], dtype=object)
    print(a, a.dtype, [type(x).__name__ for x in a], np.apply_along_axis(sum, 0, np.eye(2)).tolist())
    print(np.piecewise([1.0, 3.0], [np.array([True, False])], [0, 9]).tolist(), np.select([[True, False]], [[1, 2]], 7).tolist())


def halves():
    h = np.array([5, 3, 9, 1, 7, 3], dtype=np.float16)
    print(np.sort(h).tolist(), h.mean(), (h * 2).dtype, np.float16(0.1), np.longdouble(2) ** 0.5 > 1.4)
    c = np.array([3 + 4j, 1 - 1j])
    print(np.abs(c).tolist(), c.conj().tolist(), np.angle(c).tolist(), (c * c).tolist(), np.sort_complex(c).tolist())


for section in (creation, printing, dtypes, indexing, ufuncs, reductions, sorting, shapes, linear, fourier, errors, text, dates,
                inputs, masked, polynomials, randoms, iteration, halves):
    if len(sys.argv) > 1 and section.__name__ not in sys.argv:
        continue
    print("##", section.__name__)
    try:
        section()
    except BaseException as error:
        print("FAILED", section.__name__, type(error).__name__, error)
print("done")

"""A name that holds an integer and then another kind of number."""


def unpacked_a(n):
    r = 0
    r, q = 1.5, 2
    return r, q


def unpacked_b(n):
    r = 0
    for _ in range(n):
        r, q = float(n), 2
    return r


def unpacked_c(n):
    r = 0
    for k in [1.5, 2.5]:
        r, q = k, 2
    return r


def unpacked_d(n):
    pair = (1.5, 2)
    r = 0
    r, q = pair
    return r


def unpacked_e(n):
    r = 0
    [r, q] = [n / 2, 1]
    return r


def unpacked_f(n):
    r = 0
    (r, q), s = (n / 2, 1), 2
    return r


def unpacked_g(n):
    r = 1
    for r, q in [(1.5, 2)]:
        pass
    return r


def unpacked_h(n):
    r = 1
    r, *q = n / 2, 1
    return r


def unpacked_i(n):
    r = 1
    r, q = "text", 1
    return r


def unpacked_j(n):
    r = 1.5
    r, q = 7, 1
    return r


def unpacked_k(n):
    r = True
    r, q = 7, 1
    return r


def unpacked_m(n):
    low, high = 0, 10
    for _ in range(3):
        low, high = (low + high) / 2, high
    return low


def unpacked_o(n):
    s = 5
    r, *s = n / 2, 1, 2
    return r, s


def unpacked_p(n):
    r = s = 1
    [[r, s], [*t]] = (n / 2, 1.5), "ab"
    return r, s, t


def unpacked_q(n):
    r = 7
    if n:
        r, x = 2.5, 1
    return r


def unpacked_q2(n):
    r = 7.5
    if n:
        r, x = 2, 1
    return r


def unpacked_q3(n):
    r = False
    if n:
        r, x = 2, 1
    return r


def unpacked_q4(n):
    done, k = False, 0
    while not done:
        k += 1
        done, x = k > 3, k
    return done, k, x


def unpacked_q5(n):
    low, high = 0, 10
    while high - low > 0.5:
        middle = (low + high) / 2
        low, high = (middle, high) if middle < 7 else (low, middle)
    return low, high


def unpacked_q6(n):
    x = y = 0
    for step in range(4):
        x, y = x + 0.5, y + 1
    return x, y


def unpacked_q7(n):
    total, mean = 0, 0
    for k in range(n):
        total, mean = total + k, (total + k) / (k + 1)
    return total, mean


def rebound_a(n):
    r = 0
    r = n / 2
    return r


def rebound_b(n):
    r = 1.5
    r = 7
    return r


def rebound_c(n):
    r = True
    r = 7
    return r


def rebound_d(n):
    r = 7
    r = True
    return r


def rebound_e(n):
    r = 1.5
    if n:
        r = 7
    return r


def rebound_f(n):
    r = 7
    if n:
        r = n / 2
    return r


def rebound_g(n):
    r = 1
    for r in [1.5, 2.5]:
        pass
    return r


def rebound_h(n):
    r = 1.5
    for r in [1, 2]:
        pass
    return r


def rebound_i(n):
    r = 1.5
    for r in range(n):
        pass
    return r


def rebound_j(n):
    r = 1
    with_r = r
    r = 2.5
    return with_r, r


def rebound_k(n):
    r = 1
    if (r := n / 2):
        pass
    return r


def rebound_m(n):
    r = 1.5
    if (r := n):
        pass
    return r



for name in sorted(globals()):
    function = globals()[name]
    if name.startswith(("unpacked_", "rebound_")):
        print(name, function(0), function(3))

r = 0
r, q = 1.5, 2
print(r, q)
r = 3
(r, q), z = (2.5, 1), 3
print(r, q, z)
r = 3
[r, *q] = 0.5, 1
print(r, q)
t = 1.5
t, q = 7, 1
print(t, q)

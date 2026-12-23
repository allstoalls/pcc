"""Annotated floating-point loop: Euler steps of a damped oscillator."""


def simulate(steps: int) -> float:
    x: float = 1.0
    v: float = 0.0
    dt: float = 1e-6
    for _ in range(steps):
        a: float = -4.0 * x - 0.1 * v
        v += a * dt
        x += v * dt
    return x


print(simulate(20_000_000))

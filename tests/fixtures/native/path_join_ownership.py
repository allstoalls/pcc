"""os.path.join releases every string it makes."""
import os.path
import resource
import sys


def run(count):
    part = "x" * 4000
    total = 0
    for index in range(count):
        total += len(os.path.join(part, part))
    return total


def peak_bytes():
    # Kilobytes, except on macOS.
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)


run(100)
before = peak_bytes()
print(run(20000), peak_bytes() - before < 20000000)

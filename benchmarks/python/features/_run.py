"""Run an identical group on each engine. The controller measures process costs."""

import sys
import time

from subject import CASES


def main():
    size = int(sys.argv[1])
    batches = int(sys.argv[2])
    selected = sys.argv[3:]
    for name, entry in CASES.items():
        if selected and name not in selected:
            continue
        operation, expected = entry
        # Warm up outside the timed region and check the fixed small answer.
        answer = operation(64)
        if answer != expected:
            raise ValueError(name + " failed its 64-iteration check")
        for scale in (1, 4, 16):
            count = size * scale
            checksum = 0
            start = time.perf_counter_ns()
            for _ in range(batches):
                checksum += operation(count)
            elapsed = time.perf_counter_ns() - start
            print(name, count, checksum, elapsed)


if __name__ == "__main__":
    main()

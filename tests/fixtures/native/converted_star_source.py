"""Constants, some of which one system lacks. See converted_star_names.py."""
import sys

PLAIN = 1
if sys.platform == "no such system":
    BRANCH = 5
    ONLY_THERE = 6
else:
    BRANCH = 7
    TAIL = 8

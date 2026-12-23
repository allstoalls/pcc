"""The exception ``queue.Empty``.

CPython implements this module in C, with ``SimpleQueue``. ``queue`` defines
its Python version of ``SimpleQueue`` when this module has none.
"""


class Empty(Exception):
    "Exception raised by Queue.get(block=0)/get_nowait()."

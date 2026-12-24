"""doctest finds and runs the examples in the docstrings of compiled code.

>>> square(3)
9
"""
import doctest
import sys
import types
import unittest


def square(x):
    """The square of a number.

    >>> square(2)
    4
    >>> [square(n) for n in range(4)]
    [0, 1, 4, 9]
    >>> square("a")
    Traceback (most recent call last):
        ...
    TypeError: can't multiply sequence by non-int of type 'str'
    >>> square(1.5)     # doctest: +ELLIPSIS
    2.2...
    """
    return x * x


class Stack:
    """A stack.

    >>> s = Stack()
    >>> s.push(1); s.push(2)
    >>> s
    Stack([1, 2])
    >>> for value in s:
    ...     print(value)
    1
    2
    >>> print("a\\n\\nb")
    a
    <BLANKLINE>
    b
    """

    def __init__(self):
        self.items = []

    def push(self, value):
        """
        >>> s = Stack()
        >>> s.push(3)
        >>> s.items
        [3]
        >>> _ = 5
        >>> 7
        7
        """
        self.items.append(value)

    def __iter__(self):
        return iter(self.items)

    def __repr__(self):
        return "Stack(" + repr(self.items) + ")"

    @property
    def size(self):
        """
        >>> Stack().size
        0
        """
        return len(self.items)

    @staticmethod
    def make():
        """
        >>> Stack.make()
        Stack([])
        """
        return Stack()


def wrong():
    """
    >>> 1 + 1
    3
    >>> print("one\\ntwo\\nthree")      # doctest: +REPORT_NDIFF
    one
    too
    three
    >>> print("one\\ntwo\\nthree")      # doctest: +REPORT_UDIFF
    one
    too
    three
    >>> print("one\\ntwo\\nthree")      # doctest: +REPORT_CDIFF
    one
    too
    three
    >>> undefined
    >>> absent.name
    1
    >>> raise ValueError("a")
    Traceback (most recent call last):
    ValueError: b
    >>> raise ValueError("a")           # doctest: +IGNORE_EXCEPTION_DETAIL
    Traceback (most recent call last):
    ValueError: b
    >>> skipped                         # doctest: +SKIP
    >>> print(" a   b ")                # doctest: +NORMALIZE_WHITESPACE
    a b
    >>> (1,
    ...  2)
    (1, 2)
    """


__test__ = {"text": """
>>> square(5)
25
"""}

TEXT = """\
Examples in a text.

>>> x = 3
>>> x + n
5
>>> import sys
>>> def f(a):
...     '''doc'''
...     return a + x
...
>>> f(1), f.__doc__, f.__name__
(4, 'doc', 'f')
>>> f(1)
5
"""

finder = doctest.DocTestFinder()
module = sys.modules[__name__]
for test in finder.find(module, "here"):
    print(test.name, len(test.examples), [e.lineno for e in test.examples][:3])
    if test.name.endswith("wrong"):
        for example in test.examples[:4]:
            print("  ", repr(example.source), repr(example.want), example.exc_msg, example.options)

print(doctest.run_docstring_examples(square, {"square": square}, name="square"))
runner = doctest.DocTestRunner(verbose=False)
for test in finder.find(module, "here"):
    if test.name.endswith("wrong"):
        test.filename = None
        output = []
        print(runner.run(test, out=output.append))
        print("".join(line for line in "".join(output).splitlines(True) if "^^^" not in line and "example" not in line
                      and "doctest.py" not in line and "compileflags" not in line))
    else:
        print(test.name, runner.run(test))
print(runner.summarize(verbose=False))

parser = doctest.DocTestParser()
test = parser.get_doctest(TEXT, {"n": 2}, "text", "text.txt", 0)
output = []
print(doctest.DocTestRunner(verbose=True).run(test, out=output.append))
print("".join(output))
print([part if isinstance(part, str) else part.source for part in parser.parse(TEXT)])
print(doctest.script_from_examples(TEXT))
for text in (">>>x = 1\n", "  >>> x = 1\n ... 2\n", ">>> x\n...y\n", ">>> 1 # doctest: +NOTHING\n"):
    try:
        parser.get_examples(text)
    except ValueError as error:
        print(error)

checker = doctest.OutputChecker()
print(checker.check_output("a...c\n", "abc\n", doctest.ELLIPSIS), checker.check_output("a...c\n", "abc\n", 0))
print(checker.check_output("True\n", "1\n", 0), checker.check_output("1\n", "True\n", doctest.DONT_ACCEPT_TRUE_FOR_1))

suite = unittest.TestSuite([doctest.DocTestCase(t) for t in finder.find(Stack, "Stack", module=module)])
result = unittest.TestResult()
suite.run(result)
print(result, [str(case) for case in suite])


class Failing(doctest.DebugRunner):
    pass


for source in (">>> 1\n2\n", ">>> absent\n"):
    try:
        Failing(verbose=False).run(parser.get_doctest(source, {}, "failing", None, 0), clear_globs=False)
    except doctest.DocTestFailure as failure:
        print("failure", failure.example.want, failure.got)
    except doctest.UnexpectedException as failure:
        print("exception", failure.exc_info[0], failure.exc_info[1])

made = types.ModuleType("made")
made.__doc__ = ">>> 2 + 2\n4\n>>> 2 + 2\n5\n"
print(doctest.testmod(made, report=False, optionflags=doctest.REPORT_ONLY_FIRST_FAILURE))
print(doctest.register_optionflag("MINE") == doctest.OPTIONFLAGS_BY_NAME["MINE"])

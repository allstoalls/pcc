"""str.split and str.rsplit (Library Reference, Text Sequence Type).

Choose non-overlapping matches from the requested end. Compare both results
and the identity of an unsplit receiver with the target interpreter.
"""
import subprocess
import sys

import pytest

from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime


PROGRAM = r'''def direct(text: str, sep: str):
    print(text.split(sep), text.rsplit(sep), text.rsplit(sep, -3))
    print(text.rsplit(sep, 1), text.rsplit(sep, 2), text.rsplit(sep, 0))


def dynamic(text, sep):
    bound = text.rsplit
    print(text.rsplit(sep), bound(sep), text.rsplit(sep=sep, maxsplit=-1))


def unchanged(text):
    print(text.split()[0] is text, text.rsplit()[0] is text,
          text.split(None, 2)[0] is text, text.rsplit(None, 1)[0] is text)
    print(text.split("::")[0] is text, text.rsplit("::")[0] is text,
          text.split(":", 0)[0] is text, text.rsplit(":", 2)[0] is text)
    print(text.split(None, 0)[0] is text, text.rsplit(None, 0)[0] is text)


class Text(str):
    pass


class Custom:
    def rsplit(self, sep):
        return "custom", sep


def main():
    print("ababa".rsplit("aba"))
    for text, sep in (("ababa", "aba"), ("aaaaa", "aa"), ("aaaaaa", "aaa"),
                      ("a\0a\0a", "a\0a"), ("猫猫猫", "猫猫"), ("🙂a🙂a🙂", "🙂a🙂"),
                      ("x::y::::z::", "::"), ("", ":"), ("lonely", "verylongseparator")):
        direct(text, sep)
        dynamic(text, sep)
    for text in ("alpha", "中文", "🙂🙂a", "back\0slash"):
        unchanged(text)
    print("  a b\tc  ".rsplit(None, 0), " a b c ".rsplit(None, 1))
    for token in (Text("abc"), Text("éé"), Text("猫猫"), Text("🙂🙂")):
        for sep in ("x", "longer", "ÿ", "Ā", "🙂", "x" * 3):
            left = token.split(sep)[0]
            right = token.rsplit(sep)[0]
            print(left is token, right is token, type(left) is str, type(right) is str)
        print(token.split()[0] is token, token.rsplit(None, 1)[0] is token)
    for n in (9223372036854775807, -9223372036854775808):
        print("ababa".rsplit("aba", n), "ababa".split("aba", n))
        print("a,b,".rsplit(",", n), "a,b,".split(",", n))
    for n in (7, 8, 15, 16, 23, 24, 31, 32, 33, 63, 64, 65):
        text = "|" + "x" * n + "ababa" + "x" * n
        print(text.split("aba"), text.rsplit("aba"), text.split("y")[0] is text)
    print(Custom().rsplit("a"))
    for n in (0, 2, -1):
        try:
            print("bad".rsplit("", n))
        except ValueError as err:
            print(type(err).__name__, str(err))


main()
'''


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_split_direction_and_identity(tmp_path, capfd, request, python_program_compiler, explicit_owned_runtime):
    reference = subprocess.run([sys.executable, "-I", "-c", PROGRAM], capture_output=True,
                               text=True, timeout=15, check=True)
    assert reference.stdout.splitlines()[0] == "['ab', '']"
    assert not reference.stderr
    assert_owned_program(
        PROGRAM, reference.stdout, tmp_path, python_program_compiler,
        request.node.callspec.params["python_program_compiler"], explicit_owned_runtime, capfd,
        provenance_probe="2",
    )

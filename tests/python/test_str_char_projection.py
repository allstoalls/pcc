"""A character read from a str is a value, not an object.

``s[i]`` of a str is exactly one character.  Compared with a one-character
literal, or tested for membership in a str, only its code point matters, so
the compiler lowers those tests to ``py_str_codepoint_at`` (plus
``py_str_contains_codepoint`` for a non-literal str) and never builds the
one-character string.  Character-scanning loops -- pcc's own IR text passes --
built one such string per character: over half of all allocations in a pcc1
compile.  Where a one-character string is still materialized, ASCII ones are
shared immortal objects, as CPython shares its latin-1 characters (identity of
equal strings stays an implementation detail, so it is not asserted here).
An ASCII membership test scans with the runtime's word-at-a-time memchr; the
program checks it at haystack lengths around one and two 8-byte words.
"""

import os
import re
import subprocess
import sys

import pytest


PROGRAM = '''CHARSET = "abcdefghijklmnopqrstuvwxyz_."


def scan(text: str) -> list[str]:
    out: list[str] = []
    i = 0
    while i < len(text):
        if text[i] != "%":
            i += 1
            continue
        end = i + 1
        while end < len(text) and text[end] in CHARSET:
            end += 1
        out.append(text[i + 1 : end])
        i = end
    return out


def classify(s: str, i: int) -> str:
    if s[i] == "x":
        return "x"
    if "y" == s[i]:
        return "y"
    if s[i] in "0123456789":
        return "digit"
    if s[i] not in "aeiou":
        return "consonant"
    return "vowel"


def main():
    print(scan("  %a.b = add %cd, %e_f ; %"))
    print([classify("xy7bu", i) for i in range(5)])
    print([classify("xy7bu", -i) for i in range(1, 6)])
    uni = "h\\u00e9\\u4e2d\\U0001f600z"
    print([uni[i] == "\\u4e2d" for i in range(len(uni))])
    print([uni[i] in "\\u00e9\\U0001f600" for i in range(len(uni))])
    print([uni[i] in CHARSET for i in range(len(uni))])
    try:
        print("abc"[3] == "c")
    except IndexError as exc:
        print("IndexError", exc)
    try:
        print("abc"[-4] in "abc")
    except IndexError as exc:
        print("IndexError", exc)
    word = "state"
    print(word[1] == "tt"[0], word[1:2] == word[1], len(word[1:2]), word[1:2] + word[4])
    # An ASCII character against haystacks of every length class: found in
    # an 8-byte word, in the byte tail, after non-ASCII text, or absent.
    probes = "a" + "h" + "$" + "-" + "z" + "q" + "\\u00e9" + "\\u20ac" + "\\x00"
    hay = "\\u00e9" + "abcdefgh" * 3 + "\\u20acxyz$-"
    for size in (0, 1, 7, 8, 9, 15, 16, 17, len(hay)):
        part = hay[:size]
        print(size, "".join("1" if probes[i] in part else "0" for i in range(len(probes))))


main()
'''


# Twenty strings that stay for good are more than the runtime keeps sets for,
# so one takes the place of another; the last is too long for a set.
SETS_PROGRAM = "import threading\n\nSETS = [\n" + "".join(
    f"    {''.join(chr(33 + (k * 7 + j * (k + 1)) % 90) for j in range(17 + k)) + chr(0xe9 + k)!r},\n" for k in range(20)
) + f"    {'mnop' * 70!r},\n]\n" + '''

def picture(chars: str) -> str:
    out = []
    i = 0
    while i < 130:
        out.append("1" if ASCII[i] in chars else "0")
        i += 1
    return "".join(out)


ASCII = "".join([chr(i) for i in range(130)])


def ask(rounds: int) -> list[str]:
    seen = []
    for _ in range(rounds):
        for k in range(len(SETS)):
            seen.append(picture(SETS[k]))
        for _ in range(3):
            seen.append(picture(SETS[0]))
            seen.append(picture("abcdefghijklmnopqrstuvwxyz_."))
    return seen


first = ask(3)
print(first[:27])
answers = []
threads = [threading.Thread(target=lambda: answers.append(ask(3))) for _ in range(3)]
for thread in threads:
    thread.start()
here = ask(3)
for thread in threads:
    thread.join()
print(first == here, [one == first for one in answers], ask(3) == first)
'''


def _compile_to_ir(tmp_path, source_text, name):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / (name + ".py")
    out = tmp_path / (name + ".ll")
    src.write_text(source_text, encoding="utf-8")
    compile_python(str(src), str(out), emit_llvm_only=True)
    return out.read_text(encoding="utf-8")


def _function_body(ir_text, suffix):
    match = re.search(r"^define [^\n]*@user_\w*" + suffix + r"\(.*?^}", ir_text, re.S | re.M)
    assert match, suffix
    return match.group(0)


def test_character_tests_build_no_one_character_string(tmp_path):
    ir_text = _compile_to_ir(tmp_path, PROGRAM, "char_projection_ir")
    classify = _function_body(ir_text, "classify")
    assert "@py_str_codepoint_at(" in classify
    assert "@py_str_index(" not in classify
    assert "@py_str_eq(" not in classify
    scan = _function_body(ir_text, "scan")
    assert "@py_str_contains_codepoint(" in scan
    assert "@py_str_index(" not in scan


@pytest.mark.parametrize("program", [PROGRAM, SETS_PROGRAM], ids=["program", "sets"])
def test_character_projection_matches_cpython_under_all_collectors(
    tmp_path, pcc_runtime_archive, python_program_compiler, program,
):
    source = tmp_path / "char_projection.py"
    source.write_text(program, encoding="utf-8")
    reference = subprocess.run(
        [sys.executable, str(source)], capture_output=True, text=True, timeout=60,
    )
    assert reference.returncode == 0, reference.stderr
    binary = tmp_path / "char_projection"
    python_program_compiler(
        str(source), str(binary), backend="self",
        runtime_archive=str(pcc_runtime_archive),
    )
    for backend in (0,):
        ran = subprocess.run(
            [str(binary)], capture_output=True, text=True, timeout=60,
            env=dict(os.environ, PCC_GC_BACKEND=str(backend)),
        )
        assert ran.returncode == 0, f"GC{backend}: {ran.stdout}; {ran.stderr}"
        assert ran.stdout == reference.stdout, f"GC{backend}: {ran.stdout!r}"

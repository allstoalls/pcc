"""`pcc FILE.java -o OUT`: a main class through the CLI, run and compared.

Step 5 of "Command-line entry" in docs/multilanguage-roadmap.md. JLS 12.1.4
`public static void main(String[] args)` and java.io.PrintStream's
print/println of int, long, short, byte, boolean and String literals (UTF-8,
an unpaired surrogate as '?'). The owned program is compiled and linked by pcc
alone; a JDK (PCC_JAVA_RAW_REFERENCE, else JAVA_HOME/bin/java) is a labeled
reference, compared on exit status, stdout and stderr.
"""
import os
import subprocess
from pathlib import Path

import pytest

from pcc.driver.cli_core import cli_main
from pcc.driver.cli_go_program import host_go_target

HOST = host_go_target()
UNAVAILABLE = None if HOST else "requires an arm64 Darwin or x86_64 Linux host for owned linking"


def _reference_java():
    explicit = os.environ.get("PCC_JAVA_RAW_REFERENCE")
    if explicit:
        return explicit
    home = os.environ.get("JAVA_HOME")
    candidate = Path(home) / "bin" / "java" if home else None
    return str(candidate) if candidate is not None and candidate.exists() else None


JAVA = _reference_java()

PROGRAMS = {
    "values": ("public class Main {\n    static int add(int a, int b) { return a + b; }\n"
               "    public static void main(String[] args) {\n        System.out.println(add(20, 22));\n"
               "        System.out.print(\"caf\\u00e9 \");\n        System.out.println(true);\n"
               "        long big = 9223372036854775807L;\n        System.out.println(big);\n"
               "        System.out.println();\n    }\n}\n",
               "42\ncafé true\n9223372036854775807\n\n"),
    "narrow-and-negative": ("public class Main {\n    public static void main(String... argv) {\n"
                            "        byte b = -128;\n        short s = 32767;\n        int m = -2147483648;\n"
                            "        System.out.print(b);\n        System.out.print(\" \");\n        System.out.print(s);\n"
                            "        System.out.print(\" \");\n        System.out.println(m);\n    }\n}\n",
                            "-128 32767 -2147483648\n"),
    "unicode-literals": ("public class Main {\n    public static void main(String args[]) {\n"
                         "        System.out.println(\"\\uD83D\\uDE00 \\u4e2d\");\n        System.out.println(\"\\uD800x\");\n"
                         "    }\n}\n",
                         "\U0001F600 \u4e2d\n?x\n"),
    "loop": ("public class Main {\n    public static void main(String[] args) {\n        int i = 0;\n"
             "        while (i < 3) {\n            System.out.println(i * 10);\n            i++;\n        }\n    }\n}\n",
             "0\n10\n20\n"),
    "character": ("public class Main {\n    public static void main(String[] args) {\n        char c = 'x';\n"
                  "        System.out.println(c);\n        System.out.print('\\u00e9');\n    }\n}\n", "x\n\u00e9"),
}


def build(tmp_path, text, name="Main"):
    source = tmp_path / (name + ".java")
    source.write_text(text)
    output = tmp_path / name.lower()
    return cli_main([str(source), "-o", str(output)]), output


def run(binary):
    result = subprocess.run([str(binary)], capture_output=True, timeout=30)
    return result.returncode, result.stdout.decode(), result.stderr.decode()


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("name", sorted(PROGRAMS))
def test_owned_java_program_runs_with_print_stream_output(name, tmp_path):
    text, stdout = PROGRAMS[name]
    built, binary = build(tmp_path, text)
    assert built == 0
    assert run(binary) == (0, stdout, "")


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE or (
    None if JAVA else "reference unrun: no JDK (PCC_JAVA_RAW_REFERENCE or JAVA_HOME)"))
@pytest.mark.parametrize("name", sorted(PROGRAMS))
def test_owned_java_program_matches_the_jdk_reference(name, tmp_path):
    text, stdout = PROGRAMS[name]
    built, binary = build(tmp_path, text)
    assert built == 0
    reference = tmp_path / "reference"
    reference.mkdir()
    (reference / "Main.java").write_text(text)
    javac = str(Path(JAVA).with_name("javac"))
    subprocess.run([javac, "-encoding", "UTF-8", "-d", str(reference), str(reference / "Main.java")],
                   check=True, capture_output=True, timeout=180)
    jdk = subprocess.run([JAVA, "-Dstdout.encoding=UTF-8", "-cp", str(reference), "Main"],
                         capture_output=True, timeout=60)
    assert run(binary) == (jdk.returncode, jdk.stdout.decode(), jdk.stderr.decode()) == (0, stdout, "")


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("text,message", [
    ("public class Main { static int run() { return 1; } }\n", "declares no public static void main"),
    ("public class Main { public static void main(String[] args) { System.out.println(args.length); } }\n", "args"),
    ("class System { }\npublic class Main { public static void main(String[] args) { System.out.println(1); } }\n",
     "Error: "),
])
def test_java_errors_fail_without_output(text, message, tmp_path, capsys):
    built, binary = build(tmp_path, text)
    assert built == 1 and not binary.exists()
    err = capsys.readouterr().err
    assert err.startswith("Error: ") and message in err

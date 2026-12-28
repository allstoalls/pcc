"""Cython reads utility files with closing and substitutes a naming module."""
import os
import subprocess
import sys

import pytest


@pytest.mark.parametrize("recursive", (False, True))
def test_template_provider_in_both_import_modes(tmp_path, recursive):
    from pcc.frontends.python.pipeline_dependency_closure import _prepare_multi_source_compile_closure

    source = tmp_path / "reader.py"
    source.write_text("from string import Template\nfrom contextlib import closing\n")
    paths, names = _prepare_multi_source_compile_closure(
        [str(source)], ["reader"], recursive_stdlib=recursive, ir_scaffold_mode="on",
    )
    for name, file in (("string", os.path.join("string", "__init__.py")), ("contextlib", "contextlib.py")):
        assert names.count(name) == 1
        assert paths[names.index(name)].endswith(os.path.join("stdlib", file))


def test_template_and_closing_match_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    """string.Template.substitute and contextlib.closing, including exceptional exit."""
    (tmp_path / "naming.py").write_text('slot = "thread_state"\n')
    (tmp_path / "utility.txt").write_text("int $slot;\n${slot} = 1; /* $$ */\n")
    program = tmp_path / "reader.py"
    program.write_text('''from string import Template, ascii_lowercase as letters
from contextlib import closing, contextmanager
import naming

class Resource:
    def __init__(self):
        self.closed = 0

    def close(self):
        self.closed += 1

def render(path):
    with closing(open(path, encoding="UTF-8")) as stream:
        text = "".join(stream.readlines())
    print(stream.closed)
    return Template(text).substitute(vars(naming))

def main():
    assert letters == "abcdefghijklmnopqrstuvwxyz"
    print(render("utility.txt"))
    print(Template("$key:$other").substitute({"key": "old", "other": 3}, key="new"))
    print(Template("${missing} $x ${$x} $0").safe_substitute(x=5))
    try:
        Template("header\\r\\nbad $1").substitute()
    except ValueError as error:
        print(str(error))
    resource = Resource()
    try:
        with closing(resource) as active:
            assert active is resource
            Template("$missing").substitute({})
    except KeyError as error:
        print(error.args[0], resource.closed)
    else:
        raise AssertionError("missing name was suppressed")

main()
''')
    binary = tmp_path / "reader"
    reference = subprocess.run(
        [sys.executable, "-E", "-s", str(program)], cwd=tmp_path, capture_output=True,
        timeout=15, check=True,
    )
    assert reference.stdout == (
        b"True\nint thread_state;\nthread_state = 1; /* $ */\n\n"
        b"new:3\n${missing} 5 ${5} $0\n"
        b"Invalid placeholder in string: line 2, col 5\nmissing 1\n"
    ).replace(b"\n", os.linesep.encode())
    python_program_compiler(str(program), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    native = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, timeout=15,
                            env={**os.environ, "PATH": "/nonexistent"})
    assert native.returncode == 0, native.stderr
    assert (native.stdout, native.stderr) == (reference.stdout, reference.stderr)


def test_local_from_import_shadows_module_template(tmp_path, pcc_runtime_archive, python_program_compiler):
    """The two Template classes in Cython.Compiler.Code have different signatures."""
    package = tmp_path / "inner"
    package.mkdir()
    (package / "__init__.py").write_text("from ._inner import *\n")
    (package / "_inner.py").write_text('''__all__ = ["Template", "describe"]

class Template:
    def __init__(self, content, name=None):
        self.text = name + content

def describe(value):
    return "local " + value
''')
    program = tmp_path / "reader.py"
    program.write_text('''from string import Template
from helper import describe

def render(text, name, cache={}):
    try:
        template = cache[text]
    except KeyError:
        from inner import Template
        template = cache[text] = Template(text, name=name)
    from inner import describe
    return describe(template.text)

print(render("one", "first:"))
print(render("one", "second:"))
print(describe(Template("$name").substitute(name="visible")))
''')
    (tmp_path / "helper.py").write_text('def describe(value):\n    return "module " + value\n')
    expected = subprocess.run([sys.executable, "-E", "-s", str(program)], cwd=tmp_path,
                              capture_output=True, check=True, timeout=15)
    assert expected.stdout == b"local first:one\nlocal first:one\nmodule visible\n".replace(b"\n", os.linesep.encode())
    binary = tmp_path / "reader"
    python_program_compiler(str(program), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    native = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, timeout=15,
                            env={**os.environ, "PATH": "/nonexistent"})
    assert native.returncode == 0, native.stderr
    assert (native.stdout, native.stderr) == (expected.stdout, expected.stderr)


def test_local_reexport_hides_class_definition(tmp_path, pcc_runtime_archive, python_program_compiler):
    """A module class has its own class slot, even without a globals entry."""
    (tmp_path / "original.py").write_text("""class Record:
    def __init__(self, content):
        self.template = content
""")
    (tmp_path / "provider.py").write_text("""from original import Record
def describe(item):
    return item.template
""")
    program = tmp_path / "consumer.py"
    program.write_text("""class Record:
    def __init__(self, content):
        self.value = content

def render(cache, text):
    if not cache:
        from provider import Record
        cache.append(Record(text))
    from provider import describe
    return describe(cache[0])

cache = []
print(render(cache, "first"), render(cache, "ignored"))
print(Record("outer").value, type(cache[0]) is Record)
""")
    expected = subprocess.run([sys.executable, "-E", "-s", str(program)], cwd=tmp_path,
                              capture_output=True, check=True, timeout=15)
    assert expected.stdout.splitlines() == [b"first first", b"outer False"]
    binary = tmp_path / ("consumer.exe" if os.name == "nt" else "consumer")
    python_program_compiler(str(program), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    native = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, timeout=15,
                            env={**os.environ, "PATH": "/nonexistent"})
    assert native.returncode == 0, native.stderr
    assert (native.stdout, native.stderr) == (expected.stdout, expected.stderr)

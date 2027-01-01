"""The variables of a package: those whose value is known before the program runs, and the code for the others
(https://go.dev/ref/spec#Package_initialization)."""
from __future__ import annotations

import heapq
import os
import re
import shlex

from . import lookup, objects
from . import types as t
from .checker import E
from .codegen import Body
from .emission import Image, Module
from .statements import Function, function_body, initializer
from .tokens import GoError
from .values import mangled, shape

_ADDRESS = "_trampoline_addr"


def package_code(program, package):
    """(a module with the function that initializes the package, {symbol of a variable: a module that defines it})"""
    code, pieces = Module(program), {}
    dynamic, zero = [], []
    for number, (file, node, variables) in enumerate(package.variables):
        found = _embedded(program, package, file, node, variables)
        if found is not None:
            pieces.update(found)
            continue
        if not node.values:
            zero += variables
            continue
        for index, function in enumerate(initializer(package, file, node, variables)):
            own = variables if len(node.values) == 1 else variables[index:index + 1]
            if len(own) == 1:
                made = _static(program, function, own[0], "%s.%d_%d." % (mangled(package.symbol), number, index))
                if made is not None:
                    if made is not True:
                        pieces[own[0].symbol()] = made
                    continue
            zero += own
            dynamic.append((own, function))
    for file in {file.path: file for file, _, _ in package.variables}.values():
        if '"embed"' in file.text and any(not used for _, _, used in getattr(file, "embeds", ())):
            raise GoError("go:embed without a variable that it applies to in " + file.path)
    for variable in zero:
        if variable.name != "_" and not (variable.linkname and program.definition(variable.symbol()) not in (
                None, variable)):
            pieces[variable.symbol()] = _outside(program, variable) or _definition(program, variable, Image(0), "")
    writer = Body(code)
    nothing = shape((), ())
    for own, function in _order(package, dynamic):
        name = mangled(function.name)
        Body(code).write_function(function, name)
        writer.emit("call void @" + name + "()")
    for function in package.initializers:
        writer.call(writer.module_code(function.instance()), nothing, [])
    writer.give_back(nothing, [], None)
    writer.finish(initial(package), nothing)
    return code, pieces


def initial(package):
    return "initialize." + mangled(package.symbol)


def _outside(program, variable):
    """The module for a variable that assembler fills with the address of a function of the system: `golang.org/x/sys`
    names them so."""
    if not variable.name.endswith(_ADDRESS):
        return None
    outside = program.dynamic.get(variable.name[:-len(_ADDRESS)])
    if outside is None:
        return None
    module = Module(program, "")
    module.declared[outside] = "declare i64 @" + outside + "()"
    module.define(mangled(variable.symbol()), "global ptr @" + outside + ", align 8")
    return module


def _definition(program, variable, image, prefix, module=None):
    module = module or Module(program, prefix)
    size, align, _, inside = t.layout(variable.type)
    name = mangled(variable.symbol())
    text = image.text() if image.data and size else "[%d x i8] zeroinitializer" % max(size, 1)
    module.define(name, "global " + text + ", align " + str(max(align, 16 if size >= 64 else 8)))
    if inside:
        module.roots.append((name, size))
    return module


def _static(program, function, variable, prefix):
    """The module that defines a variable with its value, True if there is nothing to do, or None."""
    (_, places, values), = function.body
    module = Module(program, prefix)
    writer, type = Body(module), variable.type
    writer.function = function

    def owned(image, type):
        name = module.unique("own")
        module.define(name, "global " + image.text() + ", align 8")
        if t.layout(type)[3]:
            module.roots.append((name, t.size(type)))
        return "@" + name

    image = Image(t.size(type))
    try:
        if not writer.static(image, 0, type, values[0], owned):
            return None
    except GoError as error:
        raise error.at(function.checker.file, function.pos)
    if places[0] is None:
        return True
    return _definition(program, variable, image, prefix, module)


# The order of the others

def _order(package, dynamic):
    """Again and again the first declaration that needs no variable without a value."""
    place = {variable: number for number, (own, _) in enumerate(dynamic) for variable in own}
    memory = {}
    needs = []
    for number, (_, function) in enumerate(dynamic):
        found, seen, work = set(), set(), [function]
        while work:
            one = work.pop()
            variables, functions = references(package, one, memory)
            found.update(place[v] for v in variables if v in place)
            for instance in functions:
                if instance not in seen:
                    seen.add(instance)
                    work.append(instance)
        found.discard(number)
        needs.append(found)
    waiting = [[] for _ in dynamic]
    for number, found in enumerate(needs):
        for one in found:
            waiting[one].append(number)
    left = [len(found) for found in needs]
    ready = [number for number, count in enumerate(left) if not count]
    while ready:
        number = heapq.heappop(ready)
        yield dynamic[number]
        for one in waiting[number]:
            left[one] -= 1
            if not left[one]:
                heapq.heappush(ready, one)
    if any(left):
        names = [own[0].name for number, (own, _) in enumerate(dynamic) if left[number]]
        raise GoError("initialization cycle for " + ", ".join(names))


def references(package, function, memory):
    """(variables, functions) of the same package that a function names."""
    found = memory.get(function)
    if found is not None:
        return found
    found = memory[function] = {}, {}
    body = function if isinstance(function, Function) else function_body(function)
    if body is None:
        return found
    variables, functions = found
    work = [body.body]
    while work:
        one = work.pop()
        kind = one.__class__
        if kind is list or kind is tuple:
            work.extend(one)
        elif kind is E:
            if one.op == "global":
                if one.x.package is package:
                    variables[one.x] = True
                continue
            instance = None
            if one.op == "function":
                instance = one.x
            elif one.op == "method":
                instance = one.y
                work.append(one.x)
            elif one.op == "method expression":
                name, outside, arguments = one.y
                method = lookup.lookup(one.x, name, outside)
                if method.method is not None:
                    instance = method.method.instance(method.owner.arguments, arguments)
            else:
                work += [one.x, one.y]
            if isinstance(instance, objects.Instance) and instance.function.package is package:
                functions[instance] = True
        elif kind is Function:
            work.append(one.body)
    return found


# Embedded files (https://pkg.go.dev/embed)

_GAP = re.compile(r"(?:\s|//[^\n]*\n)*(?:var\b[\s(]*)?(?:\s|//[^\n]*\n)*")


def _embedded(program, package, file, node, variables):
    patterns = []
    for row in getattr(file, "embeds", ()):
        start, words, _ = row
        if start < node.pos and not patterns or patterns:
            end = file.text.find("\n", start) + 1
            gap = file.text[end:node.names[0].pos]
            if start < node.pos and _GAP.fullmatch(gap):
                lexer = shlex.shlex(words, posix=True)
                lexer.whitespace_split, lexer.quotes, lexer.escape = True, '"`', ""
                patterns += list(lexer)
                row[2] = True
    if not patterns or node.values:
        return None
    variable, type = variables[0], variables[0].type
    files = _matching(package.directory, patterns)
    module = Module(program, mangled(variable.symbol()) + ".")
    image = Image(t.size(type))
    if type.underlying is t.STRING or isinstance(type.underlying, t.SliceType):
        with open(next(path for _, path in files if path is not None), "rb") as stream:
            data = stream.read()
        if data:
            if type.underlying is t.STRING:
                image.pointers[0] = module.string(data)[1]
            else:
                from .emission import byte_text
                name = module.unique("own")
                module.define(name, "internal global " + byte_text(data) + ", align 8")
                image.pointers[0] = "@" + name
                image.data[16:24] = len(data).to_bytes(8, "little")
            image.data[8:16] = len(data).to_bytes(8, "little")
    else:
        rows, number = Image(48 * len(files)), 0
        for name, path in files:
            at = 48 * number
            encoded = name.encode("utf-8", "surrogateescape")
            rows.pointers[at] = module.string(encoded)[1]
            rows.data[at + 8:at + 16] = len(encoded).to_bytes(8, "little")
            if path is not None:
                with open(path, "rb") as stream:
                    data = stream.read()
                if data:
                    rows.pointers[at + 16] = module.string(data)[1]
                    rows.data[at + 24:at + 32] = len(data).to_bytes(8, "little")
            number += 1
        name, head = module.unique("rows"), module.unique("list")
        module.define(name, "internal constant " + rows.text() + ", align 8")
        listed = Image(24)
        listed.pointers[0] = "@" + name
        listed.data[8:16] = listed.data[16:24] = len(files).to_bytes(8, "little")
        module.define(head, "internal constant " + listed.text() + ", align 8")
        image.pointers[0] = "@" + head
    return {variable.symbol(): _definition(program, variable, image, "", module)}


def _matching(directory, patterns):
    """[(name, path)] in the order of `embed.FS`: by directory, then by name. A directory has no path."""
    import glob

    found = {}

    def add(name):
        path = os.path.join(directory, name)
        found[name] = path
        above = os.path.dirname(name)
        while above:
            found[above + "/"] = None
            above = os.path.dirname(above)

    for pattern in patterns:
        hidden = pattern.startswith("all:")
        pattern = pattern[4:] if hidden else pattern
        names = sorted(glob.glob(pattern, root_dir=directory, include_hidden=True)) if pattern != "." else ["."]
        if not names:
            raise GoError("pattern " + pattern + ": no matching files found in " + directory)
        for name in names:
            path = os.path.join(directory, name)
            if not os.path.isdir(path):
                add(name)
                continue
            for place, inner, files in os.walk(path):
                if not hidden:
                    inner[:] = [one for one in inner if one[0] not in "._"]
                inner[:] = [one for one in inner if not os.path.exists(os.path.join(place, one, "go.mod"))]
                for one in files:
                    if hidden or one[0] not in "._":
                        add(os.path.normpath(os.path.relpath(os.path.join(place, one), directory)))

    def order(row):
        name = row[0].rstrip("/")
        above, _, last = name.rpartition("/")
        return above or ".", last

    return sorted(found.items(), key=order)

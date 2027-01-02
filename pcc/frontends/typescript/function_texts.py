"""`Function(...)` with texts that the compiler knows: the functions are compiled with the program.

The texts can be constants, or a sum whose other parts are the whole parameter
list of a function expression in the body, as in

    Function("f", "return function (" + names + ") { return f.apply(this, arguments) }")

Such a list gives that function its `length`. Its names have to be names that
the function does not mention, which is checked when the program runs. The
functions see the globals and nothing of the place where they are made. Any
other call reaches the function `function_of` of the runtime, which throws the
error of a JavaScript engine that makes no code from texts.
"""
import json
import re

from ..source_tree import Node, SourceError
from .commonjs import nodes
from .statements import parse_source

COUNT = '''((_list, _used) => {
  const text = String(_list), names = text.trim() === "" ? [] : text.split(",").map(name => name.trim())
  for (const name of names) if (!/^[A-Za-z_$][\\w$]*$/.test(name) || _used.includes(name))
    throw new EvalError("Code generation from strings disallowed for this context")
  return names.length
})'''
GROUPING = ("parenthesized", "non_null", "as", "satisfies")
BEFORE, AFTER = re.compile(r"function\s*([A-Za-z_$][\w$]*\s*)?\(\s*\Z"), re.compile(r"\s*\)")


def parts_of(node):
    """The constant texts and the other nodes of a sum."""
    while node.kind in GROUPING:
        node = node.children[0]
    if node.kind == "string":
        return [node.value]
    if node.kind == "template" and len(node.children) == 1 and node.children[0].value[0] is not None:
        return [node.children[0].value[0]]
    if node.kind == "binary" and node.value == "+":
        found = parts_of(node.children[0]) + parts_of(node.children[1])
        return found if any(isinstance(part, str) for part in found) else [node]
    return [node]


def function_node(arguments, filename):
    """(syntax of the function, syntax of its computed parts) or None if the compiler cannot know the text."""
    texts = [parts_of(argument) for argument in arguments]
    if any(len(parts) != 1 or not isinstance(parts[0], str) for parts in texts[:-1]):
        return None
    body, computed = "", []
    for part in texts[-1] if texts else ():
        if isinstance(part, str):
            body += part
        else:
            computed.append((len(body), part))
    for at, _ in computed:
        if not BEFORE.search(body, 0, at) or not AFTER.match(body, at):
            return None
    for index, (at, _) in reversed(list(enumerate(computed))):
        body = f"{body[:at]}...list${index}$list{body[at:]}"
    head = ",".join(parts[0] for parts in texts[:-1])
    try:
        # Each text is complete on its own: one that closes the function early is no body.
        parse_source(f"(function ({head}\n) {{}})", filename)
        parse_source(body, filename, returns=True)
        module = parse_source(f"(function anonymous({head}\n) {{\n{body}\n}})", filename)
    except SourceError as error:
        if "unsupported" in (error.code or ""):
            raise
        return None
    function = module.children[0].children[0].children[0]
    if not is_strict(function.children[-1]):
        globalize(function)
    if computed and not fill(function, len(computed)):
        return None
    return function, [part for _, part in computed]


def with_parts(function, count):
    """An arrow function that takes the computed parts and gives the function."""
    names = ", ".join(f"list${index}$list" for index in range(count))
    module = parse_source(f"(({names}) => 0)", function.position.filename)
    arrow = module.children[0].children[0].children[0]
    arrow.children[-1] = function
    return arrow


def is_strict(block):
    for statement in block.children:
        if statement.kind != "expression_statement" or statement.children[0].kind != "string":
            return False
        if statement.children[0].value == "use strict":
            return True
    return False


def globalize(node):
    """`this` of a function that is not strict is the global object if the call gives none."""
    for index, child in enumerate(node.children):
        if child.kind == "this":
            node.children[index] = Node("binary", child.position, "??", [
                child, Node("identifier", child.position, "globalThis")])
        elif child.kind not in ("class_expression", "class_declaration"):
            globalize(child)


def fill(function, count):
    """Give each function with a computed list its `length`. False if something else has such a list."""
    found = 0
    for node in list(nodes(function)):
        for at, child in enumerate(node.children):
            if child.kind != "function_expression":
                continue
            parameters = next(item for item in child.children if item.kind == "parameters").children
            name = re.fullmatch(r"list\$(\d+)\$list", parameters[0].children[-1].value or "") if len(parameters) == 1 \
                and parameters[0].children[-1].kind == "identifier" else None
            if name is None:
                continue
            parameters.clear()
            used = sorted({item.value for item in nodes(child) if item.kind == "identifier" and isinstance(item.value, str)})
            call = parse_source(f'''Object.defineProperty(0, "length", {{
                value: {COUNT}({name[0]}, {json.dumps(used)}), configurable: true }})''', child.position.filename)
            call = call.children[0].children[0]
            call.children[-1].children[0] = child
            child.text = child.text[0], 1, 0  # Nobody knows its text.
            node.children[at] = call
            found += 1
    return found == count

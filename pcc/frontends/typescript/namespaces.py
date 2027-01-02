"""Objects with all exports of a file: `import * as x` used as a value, `import()` and `require` of a module.

A file gets a function for each kind of such an object that the program needs.
It makes the object once. The functions are written as syntax, so that they are
resolved like any other code of the file:

    *space*     the namespace of a module, whose properties read the variables of the file. For a CommonJS
                file it holds the names that `exported_names` finds and `default`, as in Node.
    *required*  what `require` of a module returns: the namespace, with `__esModule` if it has a default export
    *star*      what TypeScript makes of a CommonJS file for `import * as x` with `esModuleInterop`

Names with a star cannot occur in a source text. A node of the kind `bound`
stands for a Binding, a File, a Required or a GlobalName.
"""
import json

from ..source_tree import Node
from .commonjs import nodes, required_name
from .statements import parse_source

SPACE, REQUIRED, STAR = "*space*", "*required*", "*star*"

MODULE = '''var _KEEP
function _NAME() {
  if (_KEEP === undefined) _KEEP = _seal({ __proto__: null, GETTERS })
  return _KEEP
}
'''
COMMON = '''var _KEEP
function _NAME() {
  const value = _load()
  if (_KEEP === undefined) _KEEP = _common(value, [NAMES])
  return _KEEP
}
'''
STARRED = '''var _KEEP
function _NAME() {
  const value = _load()
  if (_KEEP !== undefined) return _KEEP
  if (value && value.__esModule) return _KEEP = value
  const found = {}
  for (const name of value === undefined || value === null ? [] : Object.getOwnPropertyNames(value)) {
    if (name === "default") continue
    const own = Object.getOwnPropertyDescriptor(value, name)
    Object.defineProperty(found, name, "get" in own || own.writable || own.configurable
      ? { enumerable: true, get: function () { return value[name] } } : own)
  }
  Object.defineProperty(found, "default", { enumerable: true, value })
  return _KEEP = found
}
'''
DYNAMIC = '_promise.resolve().then(() => _space)'
MISSING = '''(value => _promise.resolve().then(() => {
  const name = String(value), first = name[0]
  const what = first === "." || first === "/" ? "module '" + (first === "." ? DIRECTORY + "/" : "") : "package '"
  throw Object.assign(new Error("Cannot find " + what + name + "' imported from " + FILE), { code: "ERR_MODULE_NOT_FOUND" })
}))(_value)'''


def order_of(name):
    return name.encode("utf-16-be", "surrogatepass")


def _filled(text, filename, bound, names=()):
    """The statements of a text. A name `_x` becomes `*x*`, or the node for what `bound` has for it."""
    module = parse_source(text, filename)
    for node in nodes(module):
        if node.kind != "identifier":
            continue
        if node.value in names:
            node.kind, node.value = "string", names[node.value]
        elif node.value.startswith("_") and not node.value.startswith("__"):
            name = node.value[1:]
            if name not in bound:
                node.value = f"*{name}*"
            elif isinstance(bound[name], Node):
                found = bound[name]
                node.kind, node.value, node.children, node.position = found.kind, found.value, found.children, found.position
            else:
                node.kind, node.value = "bound", bound[name]
    return module.children


def space_source(file, name, calls):
    """The statements that define the function `name` of a file. `calls` has the functions of the system."""
    text = {STAR: STARRED, SPACE: COMMON}[name] if file.require is not None else MODULE
    text = text.replace("KEEP", f"kept {name}".replace("*", "").replace(" ", "")).replace("NAME()", name.strip("*") + "()")
    bound = dict(calls)
    if file.require is not None:
        text = text.replace("NAMES", ", ".join(
            json.dumps(item) for item in sorted([*exported_names(file), "default"], key=order_of)))
        return _filled(text, file.filename, bound)
    found = {item: file.exported(item) for item in file.exported_names()}
    if name == REQUIRED and "default" in found and "__esModule" not in found:
        found["__esModule"] = None
    getters = []
    for index, item in enumerate(sorted(found, key=order_of)):
        value = "true" if found[item] is None else f"_{index}"
        bound[str(index)] = found[item]
        getters.append(f"get {json.dumps(item)}() {{ return {value} }}")
    return _filled(text.replace("GETTERS", ", ".join(getters)), file.filename, bound)


def import_source(filename, directory, promise, space, value):
    """The expression for `import()` of a File or Required, or of the syntax node `value` if there is no such file."""
    if space is not None:
        found = _filled(DYNAMIC, filename, {"promise": promise, "space": space})
    else:
        found = _filled(MISSING, filename, {"promise": promise, "value": value}, {"FILE": filename, "DIRECTORY": directory})
    return found[0].children[0]


# The exports of a CommonJS file, with the rules of the parser that Node has for them (cjs-module-lexer).


def _is_exports(node):
    if node.kind == "member":
        return [(child.kind, child.value) for child in node.children] == [("identifier", "module"), ("identifier", "exports")]
    return node.kind == "identifier" and node.value == "exports"


def _is_call_of(node, holder, name):
    callee = node.children[0]
    return callee.kind == "member" and callee.children[0].kind == "identifier" and (
        callee.children[0].value, callee.children[1].value) == (holder, name)


def _describes_export(node):
    """Whether the third argument of `Object.defineProperty(exports, "x", ...)` has one of the known forms."""
    if node.kind != "object":
        return False
    members = list(node.children)
    if members and members[0].kind == "property" and members[0].children[0].value == "enumerable":
        if members.pop(0).children[1].kind != "true":
            return False
    if not members:
        return False
    first = members[0]
    name = first.children[0].value
    if first.kind == "property" and name == "value":
        return True
    function = first.children[1] if first.kind == "property" else first
    if name != "get" or function.kind not in ("function_expression", "method") or len(members) > 1:
        return False
    body = function.children[-1].children
    if len(body) != 1 or body[0].kind != "return" or not body[0].children:
        return False
    value = body[0].children[0]
    if value.kind == "member" or value.kind == "index" and value.children[1].kind == "string":
        value = value.children[0]
    return value.kind == "identifier"


def _literal(node, names, others):
    """The names in `module.exports = { ... }`, up to the first member that the parser does not know."""
    for child in node.children:
        key = child.children[0]
        if child.kind == "spread":
            if required_name(key) is not None:
                others.append(required_name(key))
            elif key.kind != "identifier":
                return
            continue
        if child.kind not in ("property", "shorthand") or key.kind not in ("identifier", "string"):
            return
        value = child.children[-1]
        plain = value.kind == "identifier"
        while value.kind in ("member", "index", "call"):
            value = value.children[0]
        if value.kind == "identifier" or child.kind == "shorthand":
            names.add(key.value)
        if not plain:
            return


def _copied(node, required):
    """The file whose names `Object.keys(x).forEach(...)` of Babel copies to the exports, or None."""
    callee = node.children[0]
    if callee.kind != "member" or callee.children[1].value != "forEach" or callee.children[0].kind != "call":
        return None
    keys = callee.children[0]
    arguments = keys.children[-1].children
    if not _is_call_of(keys, "Object", "keys") or len(arguments) != 1 or arguments[0].value not in required:
        return None
    body = node.children[-1]
    copies = any(child.kind == "index" and child.children[0].value == arguments[0].value for child in nodes(body))
    skips = any(child.kind == "string" and child.value == "__esModule" for child in nodes(body))
    return required[arguments[0].value] if copies and skips and any(_is_exports(child) for child in nodes(body)) else None


def _wrapped_require(node):
    """The name in `require("x")` or `_interopRequireWildcard(require("x"))`."""
    if node.kind == "call" and node.children[0].value == "_interopRequireWildcard" and node.children[-1].children:
        node = node.children[-1].children[0]
    return required_name(node)


def exported_names(file, visited=()):
    """The names that the namespace of a CommonJS file has, without `default`, in order."""
    names, others, required = set(), [], {}
    found = sorted(nodes(file.node), key=lambda node: (node.position.line, node.position.column))
    for node in found:
        if node.kind == "variable" and len(node.children) > 1:
            name = _wrapped_require(node.children[-1].children[0]) if node.children[-1].children else None
            if name is not None:
                required[node.children[0].value] = name
        elif node.kind == "assignment" and node.value == "=":
            target, value = node.children
            if target.kind == "member" and _is_exports(target):
                others.clear()
                if value.kind == "object":
                    _literal(value, names, others)
                elif required_name(value) is not None:
                    others.append(required_name(value))
            elif target.kind == "member" and _is_exports(target.children[0]):
                names.add(target.children[1].value)
            elif target.kind == "index" and _is_exports(target.children[0]) and target.children[1].kind == "string":
                names.add(target.children[1].value)
        elif node.kind == "call" and node.children[-1].kind == "arguments":
            arguments = node.children[-1].children
            callee = node.children[0]
            last = callee.children[-1] if callee.kind == "member" else callee
            if _is_call_of(node, "Object", "defineProperty") and len(arguments) == 3:
                if _is_exports(arguments[0]) and arguments[1].kind == "string" and _describes_export(arguments[2]):
                    names.add(arguments[1].value)
            elif last.value in ("__export", "__exportStar") and arguments and required_name(arguments[0]) is not None:
                others.append(required_name(arguments[0]))
            elif _copied(node, required) is not None:
                others.append(_copied(node, required))
    for other in others:
        source = file.links.get(other)
        if source is not None and source.require is not None and source is not file and source not in visited:
            names.update(exported_names(source, (*visited, file)))
    return sorted(names - {"default"}, key=order_of)

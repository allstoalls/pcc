"""CommonJS files, whose statements run when `require` first asks for them.

Such a file becomes a module with one function around its statements. Names
with a star cannot occur in a source text, so the file sees only the five
parameters that Node gives it:

    *load*   runs the file unless it has started, and returns `module.exports`
    *own*    its object `module`
    *find*   `require` of what the program has no source for

`require` of a text stands for a call of `*load*` of that file.
"""
import json
import os.path

from ..source_tree import Node
from .statements import parse_source

WRAPPER = '''let _started = false
let _own = _fresh()
function _fresh() {
  return { id: FILE, path: DIRECTORY, exports: {}, filename: FILE, loaded: false, children: [], paths: [] }
}
function _find(name) {
  if (typeof name !== "string") {
    const wrong = new TypeError('The "id" argument must be of type string. Received ' +
      (name === undefined || name === null ? String(name) : "a value of type " + typeof name))
    throw Object.assign(wrong, { code: "ERR_INVALID_ARG_TYPE" })
  }
  throw Object.assign(new Error("Cannot find module '" + name + "'\\nRequire stack:\\n- " + FILE),
    { code: "MODULE_NOT_FOUND", requireStack: [FILE] })
}
function _load() {
  if (_started) return _own.exports
  _started = true
  let done = false
  try {
    _body.call(_own.exports, _own.exports, _find, _own, FILE, DIRECTORY)
    done = true
  } finally {
    if (!done) {
      _started = false
      _own = _fresh()
    }
  }
  _own.loaded = true
  return _own.exports
}
const _body = function (exports, require, module, __filename, __dirname) {}
'''


def _nodes(root):
    pending = [root]
    while pending:
        node = pending.pop()
        yield node
        pending.extend(node.children)


def required(node):
    """The texts for which a file calls `require`, in the order of the source."""
    found = [(child.position.line, child.position.column, text) for child in _nodes(node)
             if (text := required_name(child)) is not None]
    return list(dict.fromkeys(text for _, _, text in sorted(found)))


def required_name(node):
    """The text in `require("text")`, or None for any other node."""
    if node.kind != "call" or node.value == "?." or node.children[0].kind != "identifier":
        return None
    arguments = node.children[-1].children
    if node.children[0].value != "require" or len(arguments) != 1 or arguments[0].kind != "string":
        return None
    return arguments[0].value


def json_module(text, filename):
    """The syntax tree of a file with JSON."""
    return parse_source(f"module.exports = JSON.parse({json.dumps(text)})", filename)


def wrap(node, filename):
    """(the module that holds the statements of a file, the parameter `require` in it)."""
    texts = {"FILE": filename, "DIRECTORY": os.path.dirname(filename)}
    module = parse_source(WRAPPER, filename)
    for child in _nodes(module):
        if child.kind == "identifier" and child.value in texts:
            child.kind, child.value = "string", texts[child.value]
        elif child.kind == "identifier" and child.value.startswith("_") and not child.value.startswith("__"):
            child.value = f"*{child.value[1:]}*"
    function = module.children[-1].children[0].children[-1]
    while function.kind != "function_expression":
        function = function.children[0]
    parameter = next(child for child in _nodes(function) if child.kind == "identifier" and child.value == "require")
    function.children[-1] = Node("block", node.position, None, node.children)
    return module, parameter

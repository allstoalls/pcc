"""`for await` in terms of other statements, and the pieces that the template names."""

from functools import cache

from ..source_tree import Node
from .statements import parse_source

# A name that starts with `$` is a variable which the program cannot name.
TEMPLATE = """
{
  const $steps = $SOURCE
  let $inside = false, $failed = false
  try {
    for (;;) {
      $inside = false
      const $step = $steps.check(await $steps.next())
      if ($step.done) break
      $inside = true
      { $HEAD; $BODY }
    }
  } catch ($error) {
    $failed = true
    throw $error
  } finally {
    if ($inside) {
      const $end = $steps.end($failed)
      if ($end !== undefined) {
        if ($failed) { try { await $end[0] } catch {} }
        else $steps.check(await $end[0])
      }
    }
  }
}
"""


@cache
def template():
    return parse_source("async function f() " + TEMPLATE, "<for await>").children[0].children[-1]


def rewritten(node, labels):
    """The block for a `for await`. The value of its loop is the labels of the statement."""
    first, source, body = node.children

    def name(text):
        return Node("identifier", node.position, "for await " + text)

    def copied(part):
        if part.kind == "identifier" and part.value.startswith("$"):
            return name(part.value[1:])
        if part.kind == "initializer" and is_place(part.children[0], "$SOURCE"):
            return Node("initializer", node.position, None, [Node("async_source", node.position, None, [source])])
        if part.kind == "expression_statement" and is_place(part.children[0], "$HEAD"):
            return head()
        if part.kind == "expression_statement" and is_place(part.children[0], "$BODY"):
            return body
        value = labels if part.kind == "for" else part.value
        return Node(part.kind, node.position, value, [copied(child) for child in part.children])

    def head():
        value = Node("member", node.position, None, [name("step"), Node("identifier", node.position, "value")])
        if first.kind == "variables":
            variable = first.children[0]
            variable = Node("variable", variable.position, variable.value,
                            [*variable.children, Node("initializer", node.position, None, [value])])
            return Node("variables", first.position, first.value, [variable])
        return Node("expression_statement", node.position, None,
                    [Node("assignment", node.position, "=", [first, value])])

    return copied(template())


def is_place(node, name):
    return node.kind == "identifier" and node.value == name

"""The comparison that translators read their source with."""
import ast

import pytest

from pcc.proof.source_shape import Unsupported, bare, body, definition, places, spelled

SOURCE = '''
class Box:
    def put(self, x):
        """Words."""
        if x > 0 and not self.full:
            self.items.append(x)  # a remark
        return self
'''
SHAPE = "if PLACE_asks:\n    self.items.append(PLACE_what)\nreturn self\n"


def read(source=SOURCE):
    return body(definition(ast.parse(source), "Box", "put"))


def test_a_place_gives_its_expression():
    found = places(read(), SHAPE, "put")
    assert {name: ast.unparse(node) for name, node in found.items()} == {"asks": "x > 0 and (not self.full)", "what": "x"}
    words = {"x > 0": "0 < x", "self.full": "full"}
    assert bare(spelled(found["asks"], words, "put")) == "0 < x and (not full)"


@pytest.mark.parametrize("old,new", [
    ("return self", "return None"),
    ("        return self\n", "        return self\n        self.items.clear()\n"),
    ("        return self\n", ""),
    ("self.items.append(x)", "self.items.append(x, 1)"),
    ("self.items.append(x)", "self.items.insert(x)"),
    ("self.items.append(x)", "self.items.append(x)\n            x = 1"),
])
def test_every_other_statement_has_to_be_known(old, new):
    assert SOURCE.count(old) == 1
    with pytest.raises(Unsupported, match="put"):
        places(read(SOURCE.replace(old, new)), SHAPE, "put")


def test_a_question_without_words_is_refused():
    with pytest.raises(Unsupported, match="asks self.full"):
        spelled(places(read(), SHAPE, "put")["asks"], {"x > 0": "0 < x"}, "put")


def test_a_second_definition_is_refused():
    with pytest.raises(Unsupported, match="2 definitions"):
        definition(ast.parse("def f(): pass\ndef f(): return 1\n"), "f")

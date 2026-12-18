"""`$` is an identifier character, as in GCC, Clang and Apple's headers."""

import pytest

from pcc.frontends.c.preprocessor import preprocess


@pytest.mark.parametrize('source,expected', (
    ('#define A$B 5\n#define A 3\nint x = A$B + A;\n', 'int x = 5 + 3;'),
    ('#define A 3\nint x = A$B, y = $A, z = A$;\n', 'int x = A$B, y = $A, z = A$;'),
    ('#define $NEW 7\n#if $NEW == 7 && defined($NEW)\nint x = $NEW;\n#endif\n', 'int x = 7;'),
    ('#define $NEW 7\n#undef $NEW\n#ifdef $NEW\nint x;\n#endif\nint y = $NEW;\n', 'int y = $NEW;'),
    ('#define CALL($x) f$($x)\nint x = CALL(2);\n', 'int x = f$(2);'),
    ('#define JOIN_(a, b) a ## b\n#define JOIN(a, b) JOIN_(a, b)\n#define SUFFIX $NEW\nint JOIN(f, SUFFIX)(void);\n',
     'int f$NEW(void);'),
    ('#define TEXT(a) #a\nconst char *x = TEXT(a$NEW);\n', 'const char *x = "a$NEW";'),
    ('#define LOG($args...) f($args)\nint x = LOG(1, 2);\n', 'int x = f(1, 2);'),
))
def test_macros_take_dollar_names(source, expected):
    assert ' '.join(preprocess(source).split()) == expected


def test_string_literals_keep_their_dollars():
    source = '__asm__("_f$NEW$LAPACK");\n'
    assert preprocess(source).strip() == source.strip()

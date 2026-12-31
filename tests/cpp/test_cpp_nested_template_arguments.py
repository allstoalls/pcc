"""The work for template arguments that are template-ids themselves. N4659 [temp.names], [temp.arg]/2."""
import pytest

from pcc.frontends.cpp import CppParser

HEAD = '''
template <class T> struct Box { T *at; };
template <class T> using Same = T;
template <class A, class B> struct Pair { A *first; B *second; };
'''


def nested(depth, inner='int'):
    for level in range(depth):
        inner = ('Box<%s>', 'Same<%s *>', 'Pair<%s, const int *>')[level % 3] % inner
    return inner


FORMS = (
    ('object', '%s object;', 'int'),
    ('parameter', 'template <class T> int f(%s value) { return 1; }', 'T'),
    ('result', 'template <class T> auto f(T value) -> decltype(static_cast<%s *>(0)) { return 0; }\n'
     'auto used = f(0);', 'T'),
    ('conversion', 'template <class T> auto f(T value) -> decltype(%s{}, 1) { return 1; }\n'
     'int used = f(0);', 'T'),
)


@pytest.mark.parametrize('form,inner', [row[1:] for row in FORMS], ids=[row[0] for row in FORMS])
def test_the_work_grows_linearly_with_the_nesting(form, inner, monkeypatch):
    calls = []
    read = CppParser._explicit_template_arguments
    monkeypatch.setattr(CppParser, '_explicit_template_arguments', lambda self, *arguments, **options: (
        calls.append(1), read(self, *arguments, **options))[1])

    def work(depth):
        calls.clear()
        CppParser('arm64-apple-darwin').parse(HEAD + form % nested(depth, inner))
        return len(calls)
    short, long = work(6), work(12)
    assert 6 <= short and long <= 3 * short

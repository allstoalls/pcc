import sys, os
import unittest

sys.path.insert(0, '..')
sys.path.insert(0, '../pcc')
from pcc.frontends.c.parse.file_parser import parse_file
from pcc.frontends.c.ast import c_ast as c_ast

# CPPPATH = 'cpp'
CPPPATH = 'gcc'


# Test successful parsing
#
class TestParsing(unittest.TestCase):
    def _find_file(self, name):
        """ Find a c file by name, taking into account the current dir can be
            in a couple of typical places
        """
        testdir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        name = os.path.join(testdir, 'c_files', name)
        assert os.path.exists(name)
        return name

    def test_without_cpp(self):
        ast = parse_file(self._find_file('example_c_file.c'))
        self.assertTrue(isinstance(ast, c_ast.FileAST))

    def test_with_cpp(self):
        memmgr_path = self._find_file('memmgr.c')
        c_files_path = os.path.dirname(memmgr_path)
        print (c_files_path)
        ast = parse_file(memmgr_path, use_cpp=True,
            cpp_path=CPPPATH,
            cpp_args=["-E", r'-I%s' % c_files_path])
        self.assertTrue(isinstance(ast, c_ast.FileAST))

        fake_libc = os.path.join(c_files_path, '..', '..',
                                 'utils', 'fake_libc_include')
        # GCC is only the preprocessor here, not the C parser. Tell PCC's
        # fake headers to declare their target va_list type rather than
        # relying on a host GCC builtin that the PCC parser never sees.
        ast2 = parse_file(self._find_file('year.c'), use_cpp=True,
            cpp_path=CPPPATH,
            cpp_args=["-E", "-U__GNUC__", r'-I%s' % fake_libc] )

        self.assertTrue(isinstance(ast2, c_ast.FileAST))
        typedefs = {node.name: node.type for node in ast2.ext
                    if isinstance(node, c_ast.Typedef)}
        self.assertIn("__builtin_va_list", typedefs)
        for name in ("__gnuc_va_list", "va_list", "__darwin_va_list"):
            self.assertIsInstance(typedefs[name], c_ast.TypeDecl)
            self.assertEqual(typedefs[name].type.names, ["__builtin_va_list"])

    def test_cpp_funkydir(self):
        # This test contains Windows specific path escapes
        if sys.platform != 'win32':
            return

        c_files_path = os.path.join('tests', 'c_files')
        ast = parse_file(self._find_file('simplemain.c'), use_cpp=True,
            cpp_path=CPPPATH, cpp_args='-I%s' % c_files_path)
        self.assertTrue(isinstance(ast, c_ast.FileAST))

    def test_no_real_content_after_cpp(self):
        # Without -E the compiler precompiles a header next to its source.
        ast = parse_file(self._find_file('empty.h'), use_cpp=True,
            cpp_path=CPPPATH, cpp_args='-E')
        self.assertTrue(isinstance(ast, c_ast.FileAST))
        self.assertEqual(ast.ext, [])


if __name__ == '__main__':
    unittest.main()

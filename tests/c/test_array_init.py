import os
import sys

this_dir = os.path.dirname(os.path.abspath(__file__))
# tests/{c,python}/<file>.py -> repo root is two levels up. This used to
# rely on tests/conftest.py's global Path.resolve/dirname shim.
parent_dir = os.path.dirname(os.path.dirname(this_dir))
sys.path.insert(0, parent_dir)
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
import unittest


class TestArrayInit(unittest.TestCase):
    def test_braced_string_array_bounds_and_terminators(self):
        source = r'''
            #include <stddef.h>
            static const char digits[2 * 2 + 1] = {"01" "23"};
            static const unsigned char bytes[] = {"a\0" "b"};
            int main(void) {
                char local[] = {"xy"};
                char exact[2] = {"ab"};
                wchar_t wide[] = {L"AB"};
                return sizeof digits == 5 && digits[3] == '3' && digits[4] == 0
                    && sizeof bytes == 4 && bytes[1] == 0 && bytes[2] == 'b'
                    && sizeof local == 3 && local[1] == 'y' && local[2] == 0
                    && sizeof exact == 2 && exact[1] == 'b'
                    && sizeof wide == 3 * sizeof(wchar_t) && wide[1] == 'B' && wide[2] == 0;
            }
        '''
        assert CEvaluator().evaluate(source) == 1

    def test_array_init_list(self):
        pcc = CEvaluator()
        ret = pcc.evaluate('''
            int main(){
                int a[3] = {10, 20, 30};
                return a[1];
            }
            ''', llvmdump=True)
        assert ret == 20

    def test_array_init_sum(self):
        pcc = CEvaluator()
        ret = pcc.evaluate('''
            int main(){
                int a[4] = {1, 2, 3, 4};
                return a[0] + a[1] + a[2] + a[3];
            }
            ''', llvmdump=True)
        assert ret == 10


if __name__ == '__main__':
    unittest.main()

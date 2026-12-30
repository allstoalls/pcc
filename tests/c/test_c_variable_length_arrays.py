"""Variable length arrays that are declared again and again in one call.

Their storage must be released when control leaves the scope or jumps back
across the declaration; it accumulated until the stack overflowed. Storage from
``__builtin_alloca`` still lasts until the function returns: ``al`` reads all
eight blocks after the loop, which other compilers release with the array. The
other results of the first program come from the platform compiler; Clang itself
exhausts the stack in the second one, which GCC runs.
"""

import pytest

from pcc.frontends.c.evaluator.c_evaluator import CEvaluator, TranslationUnit
from tests.owned_c_corpus import run_owned_c_corpus

PROGRAMS = (
    ("scopes", r"""
int printf(const char *, ...); void *memset(void *, int, unsigned long);
static long lo; static int fill(int *p, int n, int v) { int s = 0; char c; if (!lo || (long)&c < lo) lo = (long)&c; for (int i = 0; i < n; i++) p[i] = v + i; for (int i = 0; i < n; i++) s += p[i]; return s; }
int loop(int n, int k) { int s = 0; for (int i = 0; i < k; i++) { int a[n]; s += fill(a, n, i); { long b[i % 7 + 1]; b[i % 7] = i; s += b[i % 7]; } a[n - 1]++; s += a[n - 1]; } return s; }
int back(int n, int k) { int i = 0, s = 0; again:; int a[n]; s += fill(a, n, i); if (++i < k) goto again; return s + a[0]; }
int outer(int n, int k) { int keep[n]; fill(keep, n, 100); int s = 0; for (int i = 0; i < k; i++) { int a[n + i % 3]; s += fill(a, n, i); if (i % 5 == 0) continue; int b[n]; s += fill(b, n, i); if (i == k - 2) break; } for (int i = 0; i < n; i++) s += keep[i] * 3; int tail[n * 2]; s += fill(tail, n * 2, 7); return s + keep[n - 1]; }
int two(int n, int k) { int s = 0; for (int i = 0; i < k; i++) { char a[n]; int b[n]; a[0] = i; b[0] = i; for (int j = 0; j < 3; j++) { int c[n]; c[0] = j; s += c[0] + a[0] + b[0]; memset(c, 0, sizeof c); } s += a[0] == (char)i && b[0] == i; } return s; }
int sw(int n, int k) { int s = 0; while (k--) switch (k & 3) { case 0: { int a[n]; s += fill(a, n, k); break; } case 1: { int b[2 * n]; s += fill(b, n, k); } default: { int c[n]; s += fill(c, n, 1); } } return s; }
int se(int n, int k) { int s = 0; for (int i = 0; i < k; i++) s += ({ int a[n]; fill(a, n, i); a[1]; }) + ({ int b[n]; b[0] = i; b[0]; }); return s; }
int wh(int n, int k) { int s = 0; do { int a[n]; s += fill(a, n, k); } while (--k); return s; }
int rec(int n) { if (!n) return 0; int s; { int a[n]; s = fill(a, n, n); } return s + rec(n - 1); }
int al(int n, int k) { char *p[8]; for (int i = 0; i < 8; i++) { int a[n]; a[0] = i; p[i] = __builtin_alloca(16); p[i][0] = a[0]; } int s = 0; for (int i = 0; i < 8; i++) s += p[i][0] << i; return s; }

int main(void) {
  printf("%d %d %d %d\n", loop(500, 30000), back(500, 30000), outer(400, 30000), two(500, 30000));
  printf("%d %d %d %d %d %d %d\n", sw(300, 30000), se(300, 30000), wh(500, 30000), rec(100), al(4, 3), 0, 0);
  char c; printf("%d\n", (long)&c - lo < 65536); return 0;
}
""", """\
2016703312 1101763311 1862211803 1350033456
462398264 900000000 1116733312 505000 1538 0 0
1
"""),
    ("computed-goto", r"""
int printf(const char *, ...);
int main(void) {
  void *targets[] = { &&again, &&done }; int runs = 0, sum = 0, n = 500;
  again:; { int a[n]; a[0] = 1; a[n - 1] = runs++; sum += a[0]; goto *targets[runs >= 30000]; }
  done: printf("%d\n", sum); return 0;
}
""", """\
30000
"""),
)


@pytest.mark.pcc_gate(platforms=("darwin", "linux"))  # Windows frames have no run-time sized part
@pytest.mark.parametrize("name,source,expected", PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_repeated_declarations_reuse_their_storage(name, source, expected, tmp_path):
    unit = TranslationUnit(name="main.c", path=str(tmp_path / "main.c"), source=source)
    result = run_owned_c_corpus(CEvaluator(), [unit], timeout=60)
    assert (result.returncode, "\n".join(line.rstrip() for line in result.stdout.splitlines()) + "\n") == (
        0, expected), result.stderr

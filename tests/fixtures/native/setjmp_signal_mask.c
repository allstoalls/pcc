#include <setjmp.h>
#include <signal.h>
#include <stdio.h>
#include <sys/time.h>
static sigjmp_buf env;
static jmp_buf plain;
static void on_alarm(int number) { siglongjmp(env, number == SIGALRM ? 5 : 6); }
static double scale(double x) { return x * 1.5; }
__attribute__((noinline)) static double floats(double a, double b, double c, int back) {
    double p = scale(a), q = scale(b), r = scale(c);
    int code = setjmp(plain);
    if (code == 0) { double z = scale(p) + scale(q); if (z > 0) longjmp(plain, back); }
    return p + q * 10 + r * 100 + code * 1000;
}
int main(void) {
    /* A handler runs with its signal blocked. Only a restored mask lets the
       second and third alarm arrive. */
    volatile int seen = 0;
    struct itimerval soon = {{0, 0}, {0, 20000}};
    signal(SIGALRM, on_alarm);
    int r = sigsetjmp(env, 1);
    if (r) seen = seen + 1;
    if (seen < 3) { setitimer(ITIMER_REAL, &soon, 0); for (;;) {} }
    printf("%d alarms, value %d\n", seen, r);
    printf("%.3f %.3f\n", floats(1, 2, 3, 0), floats(4, 5, 6, -2));
    return 0;
}

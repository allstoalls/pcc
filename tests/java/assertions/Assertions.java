package features;

import java.util.function.IntUnaryOperator;

/** Each case shows what an assert statement evaluates and how it fails. */
public class Assertions {
    static int p(String s, int v) {
        System.out.println(s);
        return v;
    }

    static class Guarded {
        final int n;

        Guarded(int n) {
            assert n > 0 : "constructor " + n;
            this.n = n;
        }
    }

    static class Initialized {
        static int x = 1;

        static { assert x == 2 : "initializer"; }
    }

    static String grow(String s) {
        assert (s = s + "x").length() > 1;
        return s;
    }

    static int detailReadsAssigned() {
        int k;
        assert (k = p("assigned", 3)) == 4 : k;
        k = 5;
        return k;
    }

    static int branches(int v) {
        if (v > 0) assert p("then", v) == 1; else assert p("else", v) == 0;
        for (int i = 0; i < 2; i++) assert p("loop", i) == i : "never";
        return v;
    }

    public static void run(int selector) {
        switch (selector) {
            case 0:
                assert p("condition", 1) == 1 : p("detail", 2);
                p("after", 0);
                break;
            case 1:
                assert p("condition", 1) == 2 : p("detail", 7);
                p("after", 0);
                break;
            case 2:
                assert p("condition", 1) == 2;
                p("after", 0);
                break;
            case 3:
                String none = null;
                assert p("condition", 1) == 2 : none;
                p("after", 0);
                break;
            case 4:
                assert p("condition", 1) == 2 : new IllegalStateException("cause");
                p("after", 0);
                break;
            case 5:
                assert p("condition", 1) == 2 : 'c';
                p("after", 0);
                break;
            case 6:
                assert p("condition", 1) == 2 : 1L << 40;
                p("after", 0);
                break;
            case 7:
                int k = 1;
                assert (k = 2) == 2;
                System.out.println(k);
                break;
            case 8:
                Boolean boxed = p("box", 1) == 1;
                assert boxed;
                p("after", 0);
                break;
            case 9:
                IntUnaryOperator f = v -> { assert v < 2 : "lambda " + v; return v + 1; };
                System.out.println(f.applyAsInt(1));
                System.out.println(f.applyAsInt(2));
                break;
            case 10:
                System.out.println(new Guarded(1).n);
                System.out.println(new Guarded(0).n);
                break;
            case 11:
                System.out.println(Initialized.x);
                break;
            case 12:
                System.out.println(grow("a"));
                break;
            case 13:
                System.out.println(detailReadsAssigned());
                break;
            case 14:
                System.out.println(branches(1) + branches(0));
                break;
            default:
                assert false : p("condition", 1) == 1;
                p("after", 0);
        }
    }
}

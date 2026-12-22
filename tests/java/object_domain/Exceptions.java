package features;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.Iterator;
import java.util.List;
import java.util.function.IntUnaryOperator;

/** Each case ends the program, mostly with an uncaught exception. */
public class Exceptions {
    static int p(String s, int v) {
        System.out.println(s);
        return v;
    }

    static int zero() { return 0; }

    static class Bad {
        static int x = p("bad", 1) / zero();
        static int y = 2;
    }

    static class BadError {
        static int x = boom();
        static int boom() { throw new AssertionError("inner"); }
    }

    static class Limit extends Exception {
        final int c;

        Limit(String m, int c, Throwable t) {
            super(m, t);
            this.c = c;
        }

        @Override
        public String getMessage() { return super.getMessage() + "#" + c; }
    }

    static class Odd extends RuntimeException {
        @Override
        public String toString() { return null; }
    }

    abstract static class Shape {
        int a;
        int f() { return g() + a; }
        abstract int g();
    }

    static class Sub extends Shape {
        int[] d;
        int g() { return d.length; }
    }

    static void check(int v) throws Limit {
        if (v > 2) { throw new Limit("limit", v, new IllegalStateException("cause", new RuntimeException())); }
    }

    static void intDivision() {
        int z = 0;
        System.out.println(1);
        System.out.println(5/z);
    }

    static void longRemainder() {
        long z = 0;
        System.out.println(5%z);
    }

    static void compoundDivision() {
        int z = 0, q = 4;
        q /= z;
    }

    static void virtualCallOnNullArray() {
        Sub s = new Sub();
        System.out.println(s.f());
    }

    static void indexAfterOperands() {
        int[] a = new int[3];
        a[p("i", 3)] = p("r", 1);
    }

    static void compoundIndex() {
        int[] a = new int[3];
        a[p("i", -1)] += p("r", 1);
    }

    static void nullArrayAfterOperands() {
        int[] a = null;
        a[p("i", 9)] = p("r", 1);
    }

    static void compoundNullArray() {
        int[] a = null;
        a[p("i", 9)] += p("r", 1);
    }

    static void receiverAfterArguments() {
        String s = null;
        s.concat("x"+p("arg", 1));
    }

    static void nullUnboxing() {
        Integer i = null;
        int j = i;
    }

    static void negativeDimension() {
        int[][] a = new int[p("a", 2)][p("b", -5)];
    }

    static void negativeInnerDimension() {
        int[][] a = new int[p("a", 0)][p("b", -5)];
    }

    static void arrayStore() {
        Object[] a = new String[2];
        a[0] = "x";
        a[1] = null;
        a[p("i", 1)] = Integer.valueOf(p("v", 3));
    }

    static void badCast() {
        Object o = "s";
        p("x", 1);
        Integer i = (Integer)o;
    }

    static void nullCast() {
        Object o = null;
        Integer i = (Integer)o;
        System.out.println(i);
        throw new RuntimeException();
    }

    static void checkedWithCauses() throws Limit {
        check(1);
        check(3);
        System.out.println("no");
    }

    static void failedInitializer() {
        System.out.println("a");
        System.out.println(Bad.y);
    }

    static void errorInInitializer() {
        System.out.println(BadError.x);
    }

    static void throwNull() {
        RuntimeException e = null;
        throw e;
    }

    static void nullDescription() {
        throw new Odd();
    }

    static void listIndex() {
        List<Integer> l = new ArrayList<>();
        l.add(1);
        l.get(1);
    }

    static void concurrentModification() {
        List<Integer> l = new ArrayList<>();
        l.add(1);
        l.add(2);
        l.add(3);
        for (Integer i : l) { l.remove(i); }
    }

    static void numberFormat() {
        System.out.println(Integer.parseInt("-2147483648")+Integer.parseInt("12",16));
        Integer.parseInt("12x");
    }

    static void noSuchElement() {
        Iterator<String> i = new HashMap<String,String>().keySet().iterator();
        System.out.println(i.hasNext());
        i.next();
    }

    static void insideLambda() {
        int[] d={0};
        IntUnaryOperator f = x -> x/d[0];
        f.applyAsInt(3);
    }

    static void nullFunction() {
        IntUnaryOperator f = null;
        f.applyAsInt(p("arg", 3));
    }

    static void unrelatedCast() {
        Object o = new Sub[1][];
        Shape s = (Shape) o;
    }

    static void castToArray() {
        Object o = new Odd();
        int[] a = (int[]) o;
    }

    static void copyOtherType() {
        int[] a = {1, 2, 3, 4};
        System.arraycopy(a, 0, a, 1, 3);
        System.out.println(a[1] + "" + a[3]);
        Object o = a;
        System.arraycopy(o, 0, new long[4], 0, 1);
    }

    static void copyReferences() {
        Object[] from = {"a", 1, "b"};
        String[] to = new String[3];
        System.arraycopy(from, 0, to, 1, 1);
        System.out.println(to[0] + to[1]);
        System.arraycopy(to, 0, new int[3], 0, 1);
    }

    static void deepRecursionThenThrow() { descend(50); }

    static int descend(int n) {
        if (n == 0) { throw new UnsupportedOperationException("bottom"); }
        return descend(n - 1) + 1;
    }

    static class Mute extends RuntimeException {
        @Override
        public String toString() { throw new IllegalStateException("inner"); }
    }

    static class Endless extends RuntimeException {
        @Override
        public String getMessage() { throw new Endless(); }
    }

    static void stringIndex() { p("i", "abc".charAt(3)); }
    static void negativeStringIndex() { p("i", "abc".charAt(-1)); }
    static void builderIndex() { p("i", new StringBuilder("abc").charAt(3)); }
    static void builderSetIndex() { new StringBuilder("abc").setCharAt(5, 'x'); }
    static void builderDeleteIndex() { new StringBuilder("abc").deleteCharAt(4); }
    static void substringRange() { System.out.println("abc".substring(2, 1)); }
    static void builderSubstring() { System.out.println(new StringBuilder("abc").substring(1, 9)); }
    static void throwingDescription() { throw new Mute(); }
    static void throwingMessage() { throw new Endless(); }

    static void exitStatus() {
        System.out.println("before");
        System.exit(7);
        System.out.println("after");
    }

    public static void run(int selector) throws Limit {
        switch (selector) {
            case 0: intDivision(); break;
            case 1: longRemainder(); break;
            case 2: compoundDivision(); break;
            case 3: virtualCallOnNullArray(); break;
            case 4: indexAfterOperands(); break;
            case 5: compoundIndex(); break;
            case 6: nullArrayAfterOperands(); break;
            case 7: compoundNullArray(); break;
            case 8: receiverAfterArguments(); break;
            case 9: nullUnboxing(); break;
            case 10: negativeDimension(); break;
            case 11: negativeInnerDimension(); break;
            case 12: arrayStore(); break;
            case 13: badCast(); break;
            case 14: nullCast(); break;
            case 15: checkedWithCauses(); break;
            case 16: failedInitializer(); break;
            case 17: errorInInitializer(); break;
            case 18: throwNull(); break;
            case 19: nullDescription(); break;
            case 20: listIndex(); break;
            case 21: concurrentModification(); break;
            case 22: numberFormat(); break;
            case 23: noSuchElement(); break;
            case 24: insideLambda(); break;
            case 25: nullFunction(); break;
            case 26: unrelatedCast(); break;
            case 27: castToArray(); break;
            case 28: copyOtherType(); break;
            case 29: copyReferences(); break;
            case 30: deepRecursionThenThrow(); break;
            case 31: stringIndex(); break;
            case 32: negativeStringIndex(); break;
            case 33: builderIndex(); break;
            case 34: builderSetIndex(); break;
            case 35: builderDeleteIndex(); break;
            case 36: substringRange(); break;
            case 37: builderSubstring(); break;
            case 38: throwingDescription(); break;
            case 39: throwingMessage(); break;
            case 40: exitStatus(); break;
            default: throw new IllegalArgumentException("selector " + selector);
        }
    }
}

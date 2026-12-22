package features;

/** Operand order, compound assignment, conversions and control flow. */
public class Evaluation {
    static int counter;
    static int next() { return ++counter; }

    static int[] array(String name, int[] a) {
        System.out.print(name + " ");
        return a;
    }

    static class Counter {
        static int made;
        int n;
        Counter() { made++; }
        int add(int k) { n += k; return n; }
        Counter self() { System.out.print("self "); return this; }
    }

    static int value(String name, int v) {
        System.out.print(name + " ");
        return v;
    }

    static long sum(long a, Integer b, char c, byte d, short e, boolean f) { return a + b + c + d + e + (f ? 1 : 0); }

    static int fib(int n) { return n < 2 ? n : fib(n - 1) + fib(n - 2); }

    public static void run() {
        int[] a = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10};
        a[next()] += next() * 10;
        a[next()]++;
        System.out.println(a[1] + " " + a[3] + " " + counter);
        array("x", a)[next()] = array("y", a)[0]--;
        long total = 0;
        for (int v : a) { total += v; }
        System.out.println("total " + total);
        counter = 0;
        Counter k = new Counter();
        k.self().n += k.self().add(value("argument", 5)) + value("right", 1);
        System.out.println(k.n + " " + Counter.made);
        Counter first = new Counter(), second = first;
        first.n = (first = new Counter()).add(3);
        System.out.println(second.n + " " + first.n);
        int i = 1;
        i = i++ + ++i;
        int j = 0;
        int[] b = new int[3];
        b[j++] = b[j] = j = 2;
        System.out.println(i + " " + b[0] + b[1] + b[2] + j);
        String z = "x";
        z = z + (z = "y") + z;
        String u = "q";
        u += (u = "w") + u;
        System.out.println(z + " " + u);
        boolean t = false;
        t |= value("or", 1) == 1;
        t &= t ^ false;
        System.out.println(t && !t || t);
        System.out.println((1L << 65) + " " + (1 << 33) + " " + (-1 >>> 28) + " " + (-1L >>> 60) + " " + (-16 >> 2));
        System.out.println((int) 3.99e10 + " " + (long) -2.5 + " " + (byte) 300 + (char) 65 + (short) 70000 + (int) 'a'
            + " " + (int) Double.NaN + " " + (long) Float.POSITIVE_INFINITY);
        char c = 'a';
        c += 1;
        c++;
        byte narrow = (byte) 200;
        narrow >>= 1;
        System.out.println(c + " " + (c + 1) + " " + (char) (c + 1) + " " + narrow + " " + sum(1, 2, 'a', (byte) -3, (short) 4, true));
        System.out.println(-7 / 2 + " " + -7 % 2 + " " + Integer.MIN_VALUE / (counter - 1) + " " + Integer.MIN_VALUE % (counter - 1)
            + " " + Long.MIN_VALUE / (counter - 1L));
        outer:
        for (int x = 0; x < 5; x++) {
            for (int y : b) {
                if (x == 2) { continue outer; }
                if (x == 4) { break outer; }
                System.out.print(x + y + ",");
            }
        }
        switch (b[0]) {
            case 2: System.out.print(" two");
            case 3: System.out.print(" three"); break;
            default: System.out.print(" none");
        }
        System.out.println(" " + fib(15));
        int[][] grid = new int[3][4];
        grid[1][2] = 5;
        int[][][] jagged = new int[2][][];
        System.out.println(grid[1][2] + grid.length + grid[0].length + " " + (jagged[1] == null));
    }
}

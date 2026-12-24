package features;

import java.util.function.IntSupplier;

/** Each case shows when an instanceof pattern matches and what its variable holds. */
public class Patterns {
    interface Shape { int area(); }

    static class Square implements Shape {
        final int side;

        Square(int side) { this.side = side; }

        public int area() { return side * side; }

        public boolean equals(Object other) {
            return this == other || other instanceof Square that && side == that.side;
        }
    }

    static class Box<T> {
        final T value;

        Box(T value) { this.value = value; }
    }

    static class Holder {
        final String text;
        int length = value instanceof String s ? s.length() : -1;
        static Object value = "field";

        Holder(Object o) {
            if (!(o instanceof String s)) {
                text = "none";
                return;
            }
            text = s + s;
        }
    }

    static int calls;

    static Object next(Object o) {
        calls++;
        System.out.println("next " + calls);
        return o;
    }

    static String describe(Object o) {
        if (o instanceof String s && s.length() > 2) return "long string " + s;
        else if (o instanceof String s) return "string " + s;
        else if (o instanceof Integer i) return "int " + (i + 1);
        else if (o instanceof int[] a) return "ints " + a.length + " " + a[0];
        else if (o instanceof Shape shape) return "shape " + shape.area();
        return "other " + (o == null);
    }

    static int guard(Object o) {
        if (!(o instanceof Square q)) {
            return -1;
        }
        Square kept = q;
        q = new Square(9);
        return kept.side * 100 + q.side;
    }

    static int count(Object[] items) {
        int total = 0;
        for (Object item : items) {
            if (!(item instanceof String s) || s.isEmpty()) continue;
            total = total * 10 + s.length();
        }
        return total;
    }

    static String retried() {
        Object r = null;
        do {
            r = next(calls < 2 ? null : "r");
        } while (!(r instanceof String s));
        return s + calls;
    }

    public static void run(int selector) {
        calls = 0;
        switch (selector) {
            case 0:
                System.out.println(describe("abc"));
                System.out.println(describe("ab"));
                System.out.println(describe(41));
                System.out.println(describe(new int[] {7, 8}));
                System.out.println(describe(new Square(5)));
                System.out.println(describe(null));
                System.out.println(describe(new Object()));
                break;
            case 1:
                System.out.println(guard(new Square(3)));
                System.out.println(guard("no"));
                break;
            case 2:
                System.out.println(count(new Object[] {"a", null, "", 5, "four", "sixsix"}));
                break;
            case 3:
                System.out.println(next("once") instanceof String s && s.equals("once") && calls == 1);
                System.out.println(!(next(null) instanceof String t) || t.isEmpty());
                break;
            case 4:
                Object o = 1;
                while (!(o instanceof String s)) {
                    o = o instanceof Integer i && i < 3 ? (Object) (i + 1) : "done";
                    System.out.println(describe(o));
                }
                System.out.println(s + s.length());
                break;
            case 5:
                Object p = "pp";
                for (int n = 0; p instanceof String s && n < 3; n += s.length()) {
                    System.out.println(s + n);
                }
                System.out.println(retried());
                break;
            case 6:
                System.out.println(new Square(2).equals(new Square(2)));
                System.out.println(new Square(2).equals(new Square(3)));
                System.out.println(new Square(2).equals("2"));
                break;
            case 7:
                Object c = "captured";
                if (c instanceof final String s) {
                    IntSupplier f = () -> s.length() + (s instanceof Object x ? 100 : 0);
                    System.out.println(f.getAsInt());
                }
                break;
            case 8:
                System.out.println(new Holder("ab").text + new Holder("ab").length);
                System.out.println(new Holder(3).text);
                break;
            case 9:
                Object b = new Box<String>("boxed");
                if (b instanceof Box<?> box && box.value instanceof String s) System.out.println(s);
                Box<String> known = new Box<>("known");
                if (known.value instanceof String s) System.out.println(s);
                break;
            case 10:
                Object big = "first";
                String kept = "";
                for (int n = 0; n < 4; n++) {
                    if (big instanceof String s) {
                        kept += s.charAt(0);
                        big = s.substring(1);
                        s = "replaced";
                        kept += s.length();
                    }
                }
                System.out.println(kept + big);
                break;
            default:
                Object trap = null;
                if (!(trap instanceof String s)) throw new IllegalStateException("no match");
                System.out.println(s);
        }
    }
}

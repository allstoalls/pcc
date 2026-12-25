package features;

/** Overriding, abstract and default methods, overload selection and casts. */
public class Dispatch {
    interface Shape {
        int area();
        @Deprecated default String label() { return "shape" + area(); }
    }

    abstract static class Base implements Shape {
        protected final int width;
        String name = "n" + 1;

        Base(int width) {
            this.width = width;
            hook();
        }

        void hook() { System.out.println("base hook " + name); }

        @Override
        public String toString() { return name + ":" + area(); }
    }

    static class Square extends Base {
        private int extra = 5;

        { extra += 2; }

        Square(int width) {
            super(width);
            extra++;
        }

        @Override
        void hook() { System.out.println("square hook " + extra + name); }

        public int area() { return width * width + extra; }
    }

    static class Rect extends Base {
        final int height;

        Rect(int width, int height) {
            super(width);
            this.height = height;
        }

        public int area() { return width * height; }

        @Deprecated @Override
        public String label() { return "rect" + super.toString() + super.name; }
    }

    /** @deprecated Annotations of every kind of declaration, without a trace in the output. */
    @Deprecated
    static class Hidden extends Rect {
        /** @deprecated */
        @Deprecated
        String name = "hidden";

        @java.lang.Deprecated Hidden() { super(1, 1); }

        String both() { return name + ((Base) this).name; }
    }

    static String over(Object o) { return "Object "; }
    static String over(String s) { return "String "; }
    static String over(long n) { return "long "; }
    static String over(Integer n) { return "Integer "; }
    static String wide(double d) { return "double "; }
    static String wide(Object o) { return "Object "; }
    static String many(String s, int... rest) { return s + rest.length + " "; }
    static String many(String s, int only) { return s + "one "; }

    public static void run() {
        Shape[] shapes = {new Square(3), new Rect(2, 7), null};
        for (Shape s : shapes) { System.out.println(s + " " + (s == null ? "none" : s.label())); }
        System.out.println(new Hidden().both());
        System.out.println(over("s") + over(3) + over('c') + over((Object) "s") + over(Integer.valueOf(3)) + over(3L));
        System.out.println(wide(3) + wide("x") + many("a") + many("b", 1) + many("c", 1, 2) + many("d", new int[3]));
        Object[] values = {1, 'c', "s", 2L, null, (byte) 1, true, new int[0], shapes};
        for (Object o : values) {
            System.out.print((o instanceof Number) + (o instanceof Comparable ? "C" : "-") + (o instanceof Object[]) + " ");
        }
        System.out.println((String) values[2] + (Integer) values[0] + ((Shape[]) values[8]).length + (Integer) null);
    }
}

package features;

/** Class initialization order and laziness, and instance initialization. */
public class Initialization {
    static StringBuilder log = new StringBuilder();

    static int note(String text, int value) {
        log.append(text).append(' ');
        return value;
    }

    static void flush(String title) {
        System.out.println(title + ": " + log);
        log.setLength(0);
    }

    static class Parent {
        static { log.append("Parent "); }
        static int x = note("x", 3);
        static final int K = 9;
        static final String S = "s" + K;
        static void touch() { note("touch", 0); }
    }

    static class Child extends Parent {
        static { log.append("Child "); }
        static int y = x + 1;
    }

    interface WithDefault {
        int V = note("V", 1);
        default void d() { log.append("d "); }
    }

    interface WithoutDefault {
        int W = note("W", 2);
        void e();
    }

    static class Impl implements WithDefault, WithoutDefault {
        static { log.append("Impl "); }
        int a = note("a", 1);
        int b;

        { b = note("b", 2); }

        Impl() { this(note("argument", 5)); log.append("Impl() "); }

        Impl(int n) { log.append("Impl(int) "); }

        public void e() { log.append("e "); }
    }

    static class Left {
        static int seen = Right.value;
        static int value = 1;
    }

    static class Right {
        static int seen = Left.value;
        static int value = 2;
    }

    static class Array {
        static { log.append("Array "); }
    }

    public static void run() {
        System.out.println(Parent.K + Parent.S);
        flush("constants");
        System.out.println(Child.x);
        flush("inherited field");
        System.out.println(Child.y);
        flush("subclass");
        Array[] none = new Array[2];
        System.out.println(none.length + " " + (none[0] instanceof Array));
        flush("array of class");
        Impl impl = new Impl();
        impl.d();
        impl.e();
        flush("instance");
        System.out.println(WithoutDefault.W);
        flush("interface field");
        Child.touch();
        System.out.println(Left.seen + " " + Left.value + " " + Right.seen + " " + Right.value);
        flush("cycle");
    }
}

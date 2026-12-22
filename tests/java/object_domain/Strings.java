package features;

/** String identity, conversion, search and formatting. */
public class Strings {
    public static void run() {
        String t = null;
        t += "z";
        t += 'c';
        t += 12L;
        t += true;
        t += 1 + 2;
        System.out.println(t + t.length() + null);
        final String q = "a";
        System.out.println(("a" == "a") + " " + (("a" + "b") == "ab") + " " + ((q + "b") == "ab") + " " + ((t + "b") == "ab"));
        System.out.println("h\u00e9 \u20acuro \ud83d\ude00".length() + "h\u00e9 \u20acuro \ud83d\ude00 \ud800x");
        System.out.println(Long.MIN_VALUE + " " + Integer.toHexString(-1) + " " + Long.toBinaryString(5) + " " + Integer.toString(-255, 16));
        StringBuilder sb = new StringBuilder();
        sb.append(1).append('x').append("yy").append(true).append(3L).append((Object) null).reverse();
        System.out.println(sb);
        System.out.println("hello".hashCode() + " " + "b".compareTo("a") + " " + "x".compareTo("xyz") + " " + "abcabc".lastIndexOf("bc")
            + "abcabc".indexOf('c') + "hello world".substring(3, 8) + "xx".replace("x", "yz") + "a,b".replace(',', ';') + " a b ".trim());
        System.out.println("abc".startsWith("ab") + " " + "abc".endsWith("bc") + " " + "abc".contains("d") + " " + "".isEmpty()
            + " " + String.valueOf(new char[] {'o', 'k'}) + " " + "abc".charAt(1) + " " + "abc".equals(new String("abc")));
        System.out.println(String.format("%5d|%-5s|%05d|%x|%c|%b|%,d|%+d|%08x|%s|%S|%.2s|%3$d|%%|%o|% d|%(d|%h",
            42, "ab", -42, 255, 'q', true, 1234567, 5, 3054, null, "up", "trunc", 8, 3, -9, "hi"));
        System.out.println(Integer.parseInt("-2147483648") + Integer.parseInt("12", 16) + Long.parseLong("99"));
    }
}

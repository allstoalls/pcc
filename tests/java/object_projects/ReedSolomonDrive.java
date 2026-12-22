package com.google.zxing.common.reedsolomon;

/** Encodes, damages and decodes in every field of the unmodified package. */
public class ReedSolomonDrive {
    private static int seed;

    private static int next(int bound) {
        seed = seed * 1103515245 + 12345;
        return (seed >>> 8) % bound;
    }

    private static void round(GenericGF field, int data, int correction) throws ReedSolomonException {
        int[] words = new int[data + correction];
        for (int i = 0; i < data; i++) { words[i] = next(field.getSize()); }
        new ReedSolomonEncoder(field).encode(words, correction);
        int[] sent = new int[words.length];
        System.arraycopy(words, 0, sent, 0, words.length);
        for (int i = 0; i < correction / 2; i++) { words[(i * 7 + 3) % words.length] ^= 1 + next(field.getSize() - 1); }
        int corrected = new ReedSolomonDecoder(field).decodeWithECCount(words, correction);
        int sum = 0;
        boolean same = true;
        for (int i = 0; i < words.length; i++) {
            sum = sum * 31 + sent[i];
            same &= words[i] == sent[i];
        }
        System.out.println(field + " base " + field.getGeneratorBase() + " sum " + sum + " corrected " + corrected + " " + same);
    }

    public static void run(int selector) throws ReedSolomonException {
        if (selector == 1) {
            int[] words = new int[40];
            for (int i = 0; i < 40; i++) { words[i] = i * 5; }
            new ReedSolomonDecoder(GenericGF.QR_CODE_FIELD_256).decode(words, 10);
            return;
        }
        seed = 12345;
        round(GenericGF.QR_CODE_FIELD_256, 30, 14);
        round(GenericGF.DATA_MATRIX_FIELD_256, 60, 28);
        round(GenericGF.AZTEC_DATA_12, 300, 100);
        round(GenericGF.AZTEC_DATA_10, 200, 40);
        round(GenericGF.AZTEC_DATA_6, 30, 20);
        round(GenericGF.AZTEC_PARAM, 5, 5);
        round(GenericGF.MAXICODE_FIELD_64, 20, 20);
        GenericGFPoly p = new GenericGFPoly(GenericGF.QR_CODE_FIELD_256, new int[] {0, 0, 3, 1, 0, 9});
        System.out.println(p + " | " + p.getDegree() + " | " + p.evaluateAt(2) + " | " + p.multiply(p) + " | " + p.addOrSubtract(p)
            + " | " + p.divide(new GenericGFPoly(GenericGF.QR_CODE_FIELD_256, new int[] {1, 7}))[1]);
    }
}

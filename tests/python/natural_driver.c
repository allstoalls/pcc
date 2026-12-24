// Runs records of the natural-number kernel from standard input and writes the results.
// A record is nine words, operation, a_count, b_count, x, y, out_count, alias and two unused ones, and then the
// digits of a and b.
// A result is the returned word, whether the words around the result are intact, and out_count digits.
typedef long long word;
enum { ROOM = 1400, GUARD = 0x5AA55AA5 };
extern word natural_read(void *bytes, word count);
extern word observe_write(int descriptor, const void *bytes, word count);
extern word pcc_natural_size(word *, word), pcc_natural_bits(word *, word);
extern word pcc_natural_compare(word *, word, word *, word);
extern word pcc_natural_add(word *, word *, word, word *, word);
extern word pcc_natural_subtract(word *, word *, word, word *, word);
extern word pcc_natural_multiply_word(word *, word *, word, word, word);
extern word pcc_natural_add_product(word *, word *, word, word);
extern word pcc_natural_subtract_product(word *, word *, word, word);
extern void pcc_natural_multiply(word *, word *, word, word *, word);
extern void pcc_natural_shift_left(word *, word *, word, word);
extern word pcc_natural_shift_right(word *, word *, word, word), pcc_natural_divide_word(word *, word *, word, word);
extern void pcc_natural_divide(word *, word *, word *, word, word *, word, word *);
extern word pcc_natural_logic(word *, word *, word, word, word *, word, word, word);
extern word pcc_natural_from_text(word *, char *, word, word), pcc_natural_from_text_room(word, word);
extern word pcc_natural_to_text(char *, word, word *, word, word), pcc_natural_to_text_room(word, word);
extern word pcc_natural_reciprocal(word);

static word head[9], a[ROOM], b[ROOM], out[ROOM + 2], work[ROOM + 1];
static unsigned char results[1 << 16];
static word used;

static int fill(void *place, word count) {
    char *at = place;
    while (count > 0) {
        word got = natural_read(at, count);
        if (got <= 0) return 0;
        at += got;
        count -= got;
    }
    return 1;
}

static void flush(void) {
    word at = 0;
    while (at < used) {
        word wrote = observe_write(1, results + at, used - at);
        if (wrote <= 0) return;
        at += wrote;
    }
    used = 0;
}

static void put(word *from, word count) {
    if (used + count * 8 > (word)sizeof results) flush();
    for (word i = 0; i < count; i++) *(word *)(results + used + i * 8) = from[i];
    used += count * 8;
}

void run(int selector) {
    (void)selector;
    while (fill(head, 9 * 8)) {
        word n = head[1], m = head[2], x = head[3], y = head[4], count = head[5], returned = 0;
        if (!fill(a, n * 8) || !fill(b, m * 8)) return;
        for (word i = 0; i < count + 2; i++) out[i] = GUARD;
        for (word i = 0; i < n + m + 2 && i <= ROOM; i++) work[i] = GUARD;
        word *r = out + 1;
        // The result may stand where an operand does: 1 is a, 2 is b.
        if (head[6] == 1) for (word i = 0; i < n; i++) r[i] = a[i];
        if (head[6] == 2) for (word i = 0; i < m; i++) r[i] = b[i];
        word *left = head[6] == 1 ? r : a, *right = head[6] == 2 ? r : b;
        switch (head[0]) {
        case 0: returned = pcc_natural_size(a, n); break;
        case 1: returned = pcc_natural_bits(a, n); break;
        case 2: returned = pcc_natural_compare(a, n, b, m); break;
        case 3: returned = pcc_natural_add(r, left, n, right, m); break;
        case 4: returned = pcc_natural_subtract(r, left, n, right, m); break;
        case 5: returned = pcc_natural_multiply_word(r, left, n, x, y); break;
        case 6:
            for (word i = 0; i < n; i++) r[i] = b[i];
            returned = pcc_natural_add_product(r, a, n, x);
            break;
        case 7:
            for (word i = 0; i < n; i++) r[i] = b[i];
            returned = pcc_natural_subtract_product(r, a, n, x);
            break;
        case 8: pcc_natural_multiply(r, a, n, b, m); break;
        case 9: pcc_natural_multiply(r, a, n, a, n); break;
        case 10: pcc_natural_shift_left(r, left, n, x); break;
        case 11: returned = pcc_natural_shift_right(r, left, n, x); break;
        case 12: returned = pcc_natural_divide_word(r, left, n, x); break;
        case 13: returned = pcc_natural_divide_word(0, a, n, x); break;
        case 14:
            pcc_natural_divide(r, r + (n - m + 1), a, n, b, m, work);
            returned = work[n + m + 1] == GUARD;
            break;
        case 15:
            pcc_natural_divide(0, r, left, n, right, m, work);
            returned = work[n + m + 1] == GUARD;
            break;
        case 16: returned = pcc_natural_logic(r, left, n, x & 1, right, m, x >> 1, y); break;
        case 17:
            returned = -2;
            if (pcc_natural_from_text_room(x, y) == count) returned = pcc_natural_from_text(r, (char *)a, x, y);
            break;
        case 18: {
            word room = pcc_natural_to_text_room(n, x);
            returned = room <= count * 8 ? pcc_natural_to_text((char *)r + count * 8 - room, room, a, n, x) : -2;
            break;
        }
        case 19: returned = pcc_natural_reciprocal(x); break;
        }
        word intact = out[0] == GUARD && out[count + 1] == GUARD;
        put(&returned, 1);
        put(&intact, 1);
        put(r, count);
    }
    flush();
}

"""Unannotated text work: formatting, splitting, joining, sorting, counting."""


def main():
    counts = {}
    size = 0
    for round_number in range(400):
        line = " ".join(f"word{(i * 7919 + round_number) % 997}" for i in range(4_000))
        words = [word.upper() for word in line.split()]
        for word in words:
            counts[word] = counts.get(word, 0) + 1
        size += len(",".join(sorted(words)))
    print(size, len(counts), max(counts.values()))


if __name__ == "__main__":
    main()

import os


def main() -> None:
    if os.path.exists("/"):
        print("yes")
    else:
        print("no")


main()

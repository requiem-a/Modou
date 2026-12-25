"""Minimal sum artifact for the bootstrap demonstration."""

import argparse


def main(argv=None):
    parser = argparse.ArgumentParser(description="Add two integers.")
    parser.add_argument("left", type=int)
    parser.add_argument("right", type=int)
    args = parser.parse_args(argv)
    print(args.left + args.right)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

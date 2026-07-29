import argparse
import sys
from pathlib import Path

from lang import Lang
from highlight import to_ansi


def run(source):
    lng = Lang()
    try:
        lng.parse(source)
    except (SyntaxError, TypeError, NameError, ValueError) as exc:
        print(f"sprig: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)


def highlight(source):
    print(to_ansi(source))

def load_source(args, parser):
    if args.code is not None:
        return args.code

    if args.file:
        path = Path(args.file)
        if not path.exists():
            print(f"sprig: no such file: {path}", file=sys.stderr)
            sys.exit(1)
        return path.read_text(encoding="utf-8")

    parser.error("expected a file or -c/--code")

def main(argv=None):
    parser = argparse.ArgumentParser(prog="sprig")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="run a Sprig program")
    run_parser.add_argument("file", nargs="?", help="path to a .sprg file")
    run_parser.add_argument("-c", "--code", help="inline Sprig source to run")

    highlight_parser = subparsers.add_parser("highlight", help="highlight code")
    highlight_parser.add_argument("file", nargs="?", help="path to highlight a .sprg file")
    highlight_parser.add_argument("-c", "--code", help="inline Sprig source to highlight")

    args = parser.parse_args(argv)

    if args.command == "run":
        run(load_source(args, run_parser))
    elif args.command == "highlight":
        highlight(load_source(args, highlight_parser))

    else:
        parser.print_help()


if __name__ == "__main__":
    main()

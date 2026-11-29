from __future__ import annotations

import argparse
import json
import sys

from locsearch import __app_name__, __version__


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        prog="locsearch",
        description="The Library of Congress digital collections, searched from a desktop window. No arguments: the window.",
    )
    parser.add_argument("--version", action="store_true")
    sub = parser.add_subparsers(dest="cmd")
    s = sub.add_parser("search", help="One loc.gov search, printed (it goes through the same cache and governor)")
    s.add_argument("query")
    s.add_argument("--format", default="search", help="photos, maps, newspapers, ... (default: everything)")
    s.add_argument("--per", type=int, default=25)
    c = sub.add_parser("congress", help="One Congress.gov lookup, printed (HR 815, PL 118-50, a member's name)")
    c.add_argument("query")
    args = parser.parse_args(argv)

    if args.version:
        print(f"{__app_name__} {__version__}")
        return 0

    if not args.cmd:
        from locsearch.shellutil import claim_single_instance, install_shortcuts
        from locsearch.window import run_window

        if not claim_single_instance():
            return 0
        if getattr(sys, "frozen", False):
            install_shortcuts()
        run_window()
        return 0

    if args.cmd == "search":
        from locsearch import loc

        out = loc.search(args.format, {"q": [args.query]}, per=args.per)
        how = "saved copy" if out.get("cached") else f"{out.get('seconds')} s"
        print(f"{out['hits']:,} hits ({how}); page 1 of {out['pages']}")
        for r in out["results"]:
            print(f"  {r['date'][:10]:<10}  {r['title'][:90]}")
        print("facets:", ", ".join(f"{g['label']} ({len(g['filters'])})" for g in out["facets"]))
        return 0
    if args.cmd == "congress":
        from locsearch import congress

        out = congress.search(args.query)
        print(json.dumps(out, indent=1)[:4000])
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

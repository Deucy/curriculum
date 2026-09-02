#!/usr/bin/env python3
"""Start the Learning Companion.

    python3 run.py                 # start and open the browser
    python3 run.py --no-browser    # start only
    python3 run.py --port 9000     # somewhere else
    python3 run.py --parent        # open straight to the parent dashboard

Nothing to install. Nothing leaves this computer.
"""

from __future__ import annotations

import argparse
import sys
import threading
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from companion import config  # noqa: E402
from companion.server import serve  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Local learning companion")
    parser.add_argument("--port", type=int, default=config.PORT)
    parser.add_argument("--host", default=config.HOST)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--parent", action="store_true",
                        help="open the parent dashboard instead of the child view")
    args = parser.parse_args()

    try:
        httpd = serve(args.host, args.port)
    except OSError as exc:
        print(f"Could not start on {args.host}:{args.port} - {exc}")
        print("Another copy may already be running. Try --port 8778.")
        return 1

    url = f"http://{args.host}:{args.port}/" + ("parent" if args.parent else "")
    print(f"\n  {config.APP_NAME}")
    print(f"  Child view:       http://{args.host}:{args.port}/")
    print(f"  Parent dashboard: http://{args.host}:{args.port}/parent")
    print(f"  Data stored in:   {config.DATA_DIR}")
    print("\n  Press Ctrl-C to stop.\n")

    if not args.no_browser:
        # Give the socket a moment before the browser races it.
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n  Stopped. See you tomorrow.")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

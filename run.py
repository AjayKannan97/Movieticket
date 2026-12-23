#!/usr/bin/env python3
"""Start the Cinemark Seat Finder on this machine."""
import argparse
import os

from seatfinder.server import make_server


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    cache = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".cache")
    server = make_server(args.port, cache_dir=cache)
    print("Seat Finder running at http://127.0.0.1:%d  (Ctrl+C to stop)" % args.port, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

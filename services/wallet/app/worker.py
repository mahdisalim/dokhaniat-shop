"""Idle worker entry point; W2 adds scheduled wallet jobs behind explicit feature flags."""
from __future__ import annotations

import signal
import threading


_stop = threading.Event()


def _request_stop(_signum, _frame):
    _stop.set()


def main() -> None:
    signal.signal(signal.SIGTERM, _request_stop)
    signal.signal(signal.SIGINT, _request_stop)
    while not _stop.wait(60):
        pass


if __name__ == "__main__":
    main()

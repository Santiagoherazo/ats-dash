#!/usr/bin/env python3
"""Punto de entrada del servidor ATS Dash para Windows/Linux."""
from __future__ import annotations

import sys

from telemetry_relay import main

if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    raise SystemExit(main())

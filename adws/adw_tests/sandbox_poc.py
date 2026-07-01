#!/usr/bin/env -S uv run
# /// script
# dependencies = []
# ///

"""
Archived sandbox POC.

The historical subprocess-based sandbox experiment is excluded from the active
OMP-backed ADW runtime. Keep this placeholder so old references fail closed
instead of installing or invoking an obsolete runtime.
"""


def main() -> int:
    print("Archived sandbox POC; excluded from active ADW runtime tests.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
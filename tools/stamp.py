#!/usr/bin/env python3
"""Write the helper's stamp into the shortcut.

The shortcut fetches its helper again whenever the stamp it carries differs
from the one the installed helper was fetched for. The stamp is the start of
the SHA-256 of src/umdl.py, so any change to the helper changes it. Run this
after changing the helper ("make stamp"); a test fails until it has been.

    python tools/stamp.py           # updates src/UMDL.cherri
    python tools/stamp.py --print   # only prints the stamp
"""
import hashlib
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def stamp():
    with open(os.path.join(ROOT, "src", "umdl.py"), "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()[:8]


def main():
    value = stamp()
    if "--print" not in sys.argv:
        path = os.path.join(ROOT, "src", "UMDL.cherri")
        with open(path, encoding="utf-8") as handle:
            source = handle.read()
        changed, count = re.subn(r'^@helperStamp = "[0-9a-f]*"', '@helperStamp = "%s"' % value, source, flags=re.M)
        if count != 1:
            sys.exit("no @helperStamp line in src/UMDL.cherri")
        if changed != source:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(changed)
    print(value)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Package the Kodi add-on zip with a single root folder `screensaver.infinidream/`."""

import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON_ID = "screensaver.infinidream"
INCLUDE = ["addon.xml", "entrypointscreensaver.py", "entrypointscript.py",
           "icon.png", "fanart.jpg", "LICENSE"]
INCLUDE_DIRS = ["resources"]
EXCLUDE_NAMES = {"__pycache__", ".DS_Store"}
EXCLUDE_SUFFIXES = (".pyc", ".pyo", ".part", ".tmp")


def addon_version():
    tree = ET.parse(os.path.join(ROOT, "addon.xml"))
    return tree.getroot().attrib["version"]


def files():
    out = []
    for name in INCLUDE:
        path = os.path.join(ROOT, name)
        if os.path.isfile(path):
            out.append(name)
    for directory in INCLUDE_DIRS:
        for base, dirs, names in os.walk(os.path.join(ROOT, directory)):
            dirs[:] = [d for d in dirs if d not in EXCLUDE_NAMES]
            for name in sorted(names):
                if name in EXCLUDE_NAMES or name.endswith(EXCLUDE_SUFFIXES):
                    continue
                rel = os.path.relpath(os.path.join(base, name), ROOT)
                out.append(rel)
    return sorted(set(out))


def build(out_dir=None):
    version = addon_version()
    out_dir = out_dir or os.path.join(ROOT, "dist")
    os.makedirs(out_dir, exist_ok=True)
    target = os.path.join(out_dir, "%s-%s.zip" % (ADDON_ID, version))
    members = files()
    if "addon.xml" not in members:
        raise SystemExit("addon.xml missing")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel in members:
            zf.write(os.path.join(ROOT, rel), ADDON_ID + "/" + rel.replace(os.sep, "/"))
    with zipfile.ZipFile(target) as zf:
        roots = set(n.split("/", 1)[0] for n in zf.namelist())
        if roots != {ADDON_ID}:
            raise SystemExit("zip root mismatch: %r" % roots)
        if ADDON_ID + "/addon.xml" not in zf.namelist():
            raise SystemExit("addon.xml missing from zip")
    return target, len(members)


if __name__ == "__main__":
    path, count = build(sys.argv[1] if len(sys.argv) > 1 else None)
    print("built %s (%d files)" % (path, count))

#!/usr/bin/env python3
"""Build the add-on zip, the Kodi repository add-on zip and the published Kodi repo layout."""

import hashlib
import os
import shutil
import sys
import zipfile
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON_ID = "screensaver.infinidream"
REPO_ADDON_ID = "repository.infinidream"
ADDON_FILES = ["addon.xml", "entrypointscreensaver.py", "entrypointscript.py", "service.py",
               "icon.png", "fanart.jpg", "LICENSE"]
ADDON_DIRS = ["resources"]
REPO_FILES = ["addon.xml", "icon.png", "fanart.jpg", "LICENSE"]
EXCLUDE_NAMES = {"__pycache__", ".DS_Store"}
EXCLUDE_SUFFIXES = (".pyc", ".pyo", ".part", ".tmp")


def _manifest(path):
    return ET.parse(os.path.join(ROOT, path)).getroot()


def _manifest_xml(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as handle:
        text = handle.read()
    return text.split("?>", 1)[1].strip() if text.startswith("<?xml") else text.strip()


def addon_members():
    out = [name for name in ADDON_FILES if os.path.isfile(os.path.join(ROOT, name))]
    for directory in ADDON_DIRS:
        for base, dirs, names in os.walk(os.path.join(ROOT, directory)):
            dirs[:] = [d for d in dirs if d not in EXCLUDE_NAMES]
            for name in sorted(names):
                if name in EXCLUDE_NAMES or name.endswith(EXCLUDE_SUFFIXES):
                    continue
                out.append(os.path.relpath(os.path.join(base, name), ROOT).replace(os.sep, "/"))
    missing = set(ADDON_FILES) - set(out)
    if missing:
        raise SystemExit("missing add-on files: %r" % sorted(missing))
    return sorted(set(out))


def make_zip(target, addon_id, version, pairs, required_extensions=()):
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for source, arcname in pairs:
            zf.write(source, addon_id + "/" + arcname)
    with zipfile.ZipFile(target) as zf:
        names = zf.namelist()
        roots = {n.split("/", 1)[0] for n in names}
        if roots != {addon_id}:
            raise SystemExit("zip root mismatch: %r" % roots)
        manifest = ET.fromstring(zf.read(addon_id + "/addon.xml"))
        if manifest.get("id") != addon_id or manifest.get("version") != version:
            raise SystemExit("addon.xml id/version mismatch in %s" % target)
        points = {e.get("point") for e in manifest.findall("extension")}
        if not set(required_extensions) <= points:
            raise SystemExit("missing extension points in %s: %r" % (target, points))
    return len(names)


def build(out_dir=None):
    out_dir = out_dir or os.path.join(ROOT, "dist")
    repo_dir = os.path.join(out_dir, "repo")
    os.makedirs(out_dir, exist_ok=True)
    shutil.rmtree(repo_dir, ignore_errors=True)
    os.makedirs(os.path.join(repo_dir, ADDON_ID))
    os.makedirs(os.path.join(repo_dir, REPO_ADDON_ID))

    version = _manifest("addon.xml").get("version")
    members = addon_members()
    addon_zip = os.path.join(out_dir, "%s-%s.zip" % (ADDON_ID, version))
    count = make_zip(addon_zip, ADDON_ID, version, [(os.path.join(ROOT, m), m) for m in members],
                     ("xbmc.ui.screensaver", "xbmc.python.script"))

    repo_version = _manifest(os.path.join(REPO_ADDON_ID, "addon.xml")).get("version")
    repo_zip = os.path.join(out_dir, "%s-%s.zip" % (REPO_ADDON_ID, repo_version))
    make_zip(repo_zip, REPO_ADDON_ID, repo_version,
             [(os.path.join(ROOT, REPO_ADDON_ID, m), m) for m in REPO_FILES],
             ("xbmc.addon.repository",))

    addons_xml = "<addons>\n%s\n%s\n</addons>\n" % (
        _manifest_xml("addon.xml"), _manifest_xml(os.path.join(REPO_ADDON_ID, "addon.xml")))
    parsed = ET.fromstring(addons_xml)
    ids = {a.get("id") for a in parsed.findall("addon")}
    if ids != {ADDON_ID, REPO_ADDON_ID}:
        raise SystemExit("addons.xml ids mismatch: %r" % ids)
    with open(os.path.join(repo_dir, "addons.xml"), "w", encoding="utf-8") as handle:
        handle.write(addons_xml)
    with open(os.path.join(repo_dir, "addons.xml.md5"), "w", encoding="utf-8") as handle:
        handle.write(hashlib.md5(addons_xml.encode("utf-8")).hexdigest())

    shutil.copy(addon_zip, os.path.join(repo_dir, ADDON_ID, os.path.basename(addon_zip)))
    shutil.copy(repo_zip, os.path.join(repo_dir, REPO_ADDON_ID, os.path.basename(repo_zip)))
    # addons.xml names icon.png/fanart.jpg relative to the add-on's datadir folder;
    # Kodi fetches them from <datadir>/<id>/icon.png, so they must be published there.
    for addon_id in (ADDON_ID, REPO_ADDON_ID):
        for asset in ("icon.png", "fanart.jpg"):
            src = os.path.join(ROOT, asset) if addon_id == ADDON_ID else os.path.join(ROOT, addon_id, asset)
            if os.path.isfile(src):
                shutil.copy(src, os.path.join(repo_dir, addon_id, asset))

    # human-facing landing page so the repo URL opens a page instead of a 404
    with open(os.path.join(ROOT, "site", "index.html"), encoding="utf-8") as handle:
        page = handle.read()
    page = page.replace("{{ADDON_VERSION}}", version).replace("{{REPO_VERSION}}", repo_version)
    if "{{" in page:
        raise SystemExit("unreplaced placeholder in site/index.html")
    with open(os.path.join(repo_dir, "index.html"), "w", encoding="utf-8") as handle:
        handle.write(page)
    if os.path.basename(addon_zip) not in page or os.path.basename(repo_zip) not in page:
        raise SystemExit("index.html does not link the built zips")
    site_img = os.path.join(ROOT, "site", "img")
    if os.path.isdir(site_img):
        shutil.copytree(site_img, os.path.join(repo_dir, "img"))
    return addon_zip, repo_zip, repo_dir, count


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else None
    addon_zip, repo_zip, repo_dir, count = build(out)
    print("built %s (%d files)" % (addon_zip, count))
    print("built %s" % repo_zip)
    print("repo layout in %s" % repo_dir)

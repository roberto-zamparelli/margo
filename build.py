#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Build a self-contained Margo for the system you run this on (Windows, macOS
or Linux): the result runs without Python being installed.

    Windows:        py build.py
    macOS / Linux:  python3 build.py

Needs Python 3.10+ and an internet connection (to download PyInstaller and the
libraries). The result is in the "dist" folder:

    Windows:  dist/Margo/Margo.exe     and  dist/Margo-<version>-windows-<cpu>.zip
    macOS:    dist/Margo.app           and  dist/Margo-<version>-macos-<cpu>.zip
    Linux:    dist/Margo/Margo         and  dist/Margo-<version>-linux-<cpu>.zip
"""

import os
import platform
import plistlib
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SYSTEM = {"Windows": "windows", "Darwin": "macos", "Linux": "linux"}[platform.system()]

# parts of the libraries Margo does not use (keeps the download small)
EXCLUDE = ["tkinter", "PIL", "yaml", "pymupdf.layout", "pymupdf4llm",
           "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtPdf", "PySide6.QtNetwork",
           "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtMultimedia",
           "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets", "PySide6.Qt3DCore",
           "PySide6.QtCharts", "PySide6.QtDataVisualization"]
# leftover files to drop from the result (path fragments)
PRUNE = ["pymupdf/layout", "pymupdf/mupdf-devel", "PySide6/Qt/translations",
         "libQt6Quick", "libQt6Qml", "libQt6Pdf"]


def run(*cmd, **kw):
    print("+", " ".join(cmd))
    subprocess.check_call(cmd, **kw)


def version():
    with open(os.path.join(HERE, "margo.py"), encoding="utf-8") as f:
        return re.search(r'^VERSION = "([^"]+)"', f.read(), re.M).group(1)


def stamp_release_version():
    """When GitHub builds for a release tagged e.g. v0.12, use 0.12 as the
    version (zip names and About window), whatever margo.py says."""
    tag = os.environ.get("GITHUB_REF_NAME", "")
    if os.environ.get("GITHUB_REF_TYPE") != "tag" or not re.match(r"^v\d", tag):
        return
    path = os.path.join(HERE, "margo.py")
    with open(path, encoding="utf-8") as f:
        src = f.read()
    src = re.sub(r'^VERSION = "[^"]*"', 'VERSION = "%s"' % tag[1:], src, count=1, flags=re.M)
    with open(path, "w", encoding="utf-8") as f:
        f.write(src)
    print("Version taken from the release tag:", tag[1:])


def main():
    stamp_release_version()
    py = sys.executable
    run(py, "-m", "pip", "install", "--upgrade", "pip")
    run(py, "-m", "pip", "install", "--upgrade", "pyinstaller", "pillow",
        "-r", os.path.join(HERE, "requirements.txt"))

    for d in ("build", "dist"):
        shutil.rmtree(os.path.join(HERE, d), ignore_errors=True)

    cmd = [py, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
           "--name", "Margo",
           "--icon", os.path.join(HERE, "assets", "margo.png"),
           "--hidden-import", "PySide6.QtSvg",
           "--collect-submodules", "pyhanko.sign",
           "--collect-submodules", "pyhanko.pdf_utils",
           "--collect-submodules", "pyhanko_certvalidator",
           ]
    for mod in EXCLUDE:
        cmd += ["--exclude-module", mod]
    cmd += [
           os.path.join(HERE, "margo.py")]
    if SYSTEM == "macos":
        cmd[-1:-1] = ["--osx-bundle-identifier", "io.github.roberto-zamparelli.margo"]
    run(*cmd, cwd=HERE)

    dist = os.path.join(HERE, "dist")
    prune(dist)
    if SYSTEM == "macos":
        app = os.path.join(dist, "Margo.app")
        fix_mac_plist(app)
        # editing Info.plist invalidates the signature: sign again (ad hoc)
        run("codesign", "--force", "--deep", "--sign", "-", app)
        exe = os.path.join(app, "Contents", "MacOS", "Margo")
    elif SYSTEM == "windows":
        exe = os.path.join(dist, "Margo", "Margo.exe")
    else:
        exe = os.path.join(dist, "Margo", "Margo")

    # make sure the packaged program really works
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    out = subprocess.run([exe, "--selftest"], env=env, capture_output=True, text=True,
                         timeout=300)
    print(out.stdout, out.stderr)
    if "selftest OK" not in out.stdout:
        sys.exit("The packaged Margo failed its self-test.")

    cpu = platform.machine().lower().replace("amd64", "x64").replace("x86_64", "x64")
    name = "Margo-%s-%s-%s.zip" % (version(), SYSTEM, cpu)
    target = os.path.join(dist, name)
    if SYSTEM == "macos":
        # ditto keeps the symbolic links and signatures inside the .app
        run("ditto", "-c", "-k", "--keepParent", app, target)
    else:
        shutil.make_archive(target[:-4], "zip", root_dir=dist, base_dir="Margo")
    print("\nDone:", target)


def prune(dist):
    for root, dirs, files in os.walk(dist, topdown=True):
        for name in list(dirs) + files:
            p = os.path.join(root, name)
            rel = p.replace(os.sep, "/")
            if any(frag in rel for frag in PRUNE):
                if os.path.isdir(p) and not os.path.islink(p):
                    shutil.rmtree(p, ignore_errors=True)
                    if name in dirs:
                        dirs.remove(name)
                else:
                    os.remove(p)


def fix_mac_plist(app):
    """Declare Margo as a PDF viewer, so Finder offers it in 'Open With'."""
    path = os.path.join(app, "Contents", "Info.plist")
    with open(path, "rb") as f:
        info = plistlib.load(f)
    info["CFBundleShortVersionString"] = version()
    info["CFBundleVersion"] = version()
    info["NSHighResolutionCapable"] = True
    info["CFBundleDocumentTypes"] = [{
        "CFBundleTypeName": "PDF document",
        "CFBundleTypeRole": "Editor",
        "LSHandlerRank": "Alternate",
        "LSItemContentTypes": ["com.adobe.pdf"],
    }]
    with open(path, "wb") as f:
        plistlib.dump(info, f)


if __name__ == "__main__":
    main()

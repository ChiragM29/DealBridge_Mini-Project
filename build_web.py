"""Build the React website into web/dist after changing anything in web/src.

    python build_web.py

Needs Node.js (https://nodejs.org) and, once, `npm install` inside web/. It calls Vite directly because `npm run build` breaks on
Windows when the folder path holds an '&' (as "CSE(AI&ML)" does). The built files are what serve_web.py shows.
"""
import shutil
import subprocess
import sys
from pathlib import Path

WEB = Path(__file__).resolve().parent / "web"

if __name__ == "__main__":
    node = shutil.which("node")
    vite = WEB / "node_modules" / "vite" / "bin" / "vite.js"
    if node is None:
        sys.exit("Node.js is not installed: get it from https://nodejs.org, then run 'npm install' in web/.")
    if not vite.exists():
        sys.exit("Run 'npm install' inside the web folder first.")
    sys.exit(subprocess.call([node, str(vite), "build"], cwd=WEB))

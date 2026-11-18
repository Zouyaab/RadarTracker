"""One-command launcher for Orbitron (Windows, macOS, Linux).

    python run.py            build the UI if needed, serve everything on http://localhost:8000, open the browser
    python run.py --dev      backend on :8000 plus the Vite dev server on :5173 (hot reload)
    python run.py --test     run every backend and frontend test
    python run.py --bench    run the Monte Carlo benchmark and write the HTML report
    python run.py --backup   no backend: serve the built UI on :8080 and play the demo recordings
    python run.py --test --e2e   also run the Playwright browser tests (uses installed Microsoft Edge)
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
DIST = FRONTEND / "dist"


def npm() -> str | None:
    return shutil.which("npm.cmd") or shutil.which("npm")


def needs_build() -> bool:
    if not (DIST / "index.html").exists():
        return True
    built = (DIST / "index.html").stat().st_mtime
    sources = [p for p in (FRONTEND / "src").rglob("*") if p.is_file()] + [FRONTEND / "index.html"]
    return any(p.stat().st_mtime > built for p in sources)


def build_frontend() -> None:
    exe = npm()
    if exe is None:
        if (DIST / "index.html").exists():
            print("[orbitron] npm not found; using the existing frontend build")
            return
        sys.exit("[orbitron] npm not found and no frontend build exists. Install Node.js 20+.")
    if not (FRONTEND / "node_modules").exists():
        print("[orbitron] installing frontend packages…")
        subprocess.run([exe, "install", "--no-audit", "--no-fund"], cwd=FRONTEND, check=True)
    print("[orbitron] building frontend…")
    subprocess.run([exe, "run", "build"], cwd=FRONTEND, check=True)


def check_python_deps() -> None:
    missing = []
    for mod in ("numpy", "scipy", "fastapi", "uvicorn", "pydantic"):
        try:
            __import__(mod)
        except ImportError:
            missing.append(mod)
    if missing:
        sys.exit(f"[orbitron] missing Python packages: {', '.join(missing)}\n"
                 f"  install with: {sys.executable} -m pip install -r backend/requirements.txt")


def open_browser_when_ready(url: str) -> None:
    import urllib.request

    def wait() -> None:
        for _ in range(60):
            try:
                urllib.request.urlopen(url + "api/health", timeout=1)
                webbrowser.open(url)
                return
            except Exception:
                time.sleep(0.5)

    threading.Thread(target=wait, daemon=True).start()


def serve(port: int, open_browser: bool) -> None:
    import uvicorn

    sys.path.insert(0, str(BACKEND))
    url = f"http://localhost:{port}/"
    print(f"[orbitron] serving on {url}  (Ctrl+C to stop)")
    if open_browser:
        open_browser_when_ready(url)
    uvicorn.run("orbitron.api.app:app", host="127.0.0.1", port=port, log_level="warning", app_dir=str(BACKEND))


def dev(port: int) -> None:
    exe = npm()
    if exe is None:
        sys.exit("[orbitron] --dev needs npm (Node.js 20+)")
    vite = subprocess.Popen([exe, "run", "dev"], cwd=FRONTEND)
    print("[orbitron] dev UI on http://localhost:5173/ (proxies the API on :8000)")
    try:
        serve(port, open_browser=False)
    finally:
        vite.terminate()


def test(e2e: bool = False) -> int:
    code = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=BACKEND).returncode
    exe = npm()
    if exe:
        code |= subprocess.run([exe, "test"], cwd=FRONTEND).returncode
        if e2e:
            if needs_build():
                build_frontend()
            code |= subprocess.run([exe, "run", "e2e"], cwd=FRONTEND).returncode
    return code


def backup(port: int, open_browser: bool) -> None:
    """Serve only the built UI (no backend, standard library only): play the demo recordings offline."""
    import functools
    import http.server

    if not (DIST / "index.html").exists():
        sys.exit("[orbitron] no frontend build yet: run `python run.py` once with Node installed")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(DIST))
    url = f"http://localhost:{port}/"
    print(f"[orbitron] BACKUP MODE (no backend): {url}  -> use 'Load recording…' at the bottom")
    if open_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    with http.server.ThreadingHTTPServer(("127.0.0.1", port), handler) as srv:
        srv.serve_forever()


def main() -> None:
    ap = argparse.ArgumentParser(description="Orbitron launcher")
    ap.add_argument("--dev", action="store_true", help="backend + Vite dev server with hot reload")
    ap.add_argument("--test", action="store_true", help="run all tests")
    ap.add_argument("--bench", action="store_true", help="run the Monte Carlo benchmark")
    ap.add_argument("--e2e", action="store_true", help="with --test: also run the Playwright browser tests")
    ap.add_argument("--backup", action="store_true", help="serve only the built UI (no backend) to play demo recordings")
    ap.add_argument("--port", type=int, default=int(os.environ.get("ORBITRON_PORT", "8000")))
    ap.add_argument("--no-browser", action="store_true", help="do not open a browser window")
    ap.add_argument("--no-build", action="store_true", help="skip the frontend build check")
    args = ap.parse_args()

    if args.backup:
        backup(args.port if args.port != 8000 else 8080, open_browser=not args.no_browser)
        return
    check_python_deps()
    if args.test:
        sys.exit(test(args.e2e))
    if args.bench:
        sys.exit(subprocess.run([sys.executable, "-m", "orbitron.benchmark"], cwd=BACKEND).returncode)
    if args.dev:
        dev(args.port)
        return
    if not args.no_build and needs_build():
        build_frontend()
    serve(args.port, open_browser=not args.no_browser)


if __name__ == "__main__":
    main()

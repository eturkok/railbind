"""Run the esbuild watcher and Uvicorn reloader together. Local development only."""
import argparse
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def stop(_signum, _frame):
    raise KeyboardInterrupt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Choose a valid TCP port.")
    if os.environ.get("RB_ENV", "development") != "development":
        parser.error("Use a development environment for the reloader.")
    os.umask(0o077)
    signal.signal(signal.SIGTERM, stop)
    children = []
    try:
        children.append(subprocess.Popen(["node", "build.mjs", "--watch"], cwd=ROOT / "web"))
        children.append(subprocess.Popen([
            sys.executable, "-m", "uvicorn", "railbind.main:app", "--app-dir", "backend",
            "--host", "127.0.0.1", "--port", str(args.port), "--reload", "--reload-dir",
            "backend/railbind", "--no-proxy-headers", "--no-access-log",
        ], cwd=ROOT))
        while all(child.poll() is None for child in children):
            time.sleep(0.25)
        return next((child.returncode for child in children if child.returncode is not None), 1)
    except KeyboardInterrupt:
        return 0
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
        for child in children:
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


if __name__ == "__main__":
    sys.exit(main())

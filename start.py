"""Start MyLifeOS from a terminal: py start.py, or py start.py --demo.

Does the same as the double-click files, for Windows computers whose Smart App
Control blocks batch files that came from the internet.
"""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
SCRIPTS = {"": "launcher.py", "--demo": "tools/run_demo.py", "--check": "tools/check_services.py"}


def main() -> int:
    choice = sys.argv[1] if len(sys.argv) > 1 else ""
    if choice not in SCRIPTS:
        print("Use one of: py start.py " + " | ".join(SCRIPTS))
        return 2
    if sys.version_info < (3, 11):
        print("Python 3.11 or later is required. Install it from https://www.python.org/downloads/ and try again.")
        return 1
    if not PYTHON.exists():
        print("Creating the private MyLifeOS Python environment...", flush=True)
        subprocess.run([sys.executable, "-m", "venv", str(ROOT / ".venv")], check=True)
    ready = subprocess.run([str(PYTHON), "-c", "import flask, flask_sqlalchemy, tzdata"], capture_output=True)
    if ready.returncode:
        print("Installing the required Python packages. Internet access is needed the first time.", flush=True)
        installed = subprocess.run([str(PYTHON), "-m", "pip", "install", "--disable-pip-version-check",
                                    "--force-reinstall", "-r", str(ROOT / "requirements.txt")])
        if installed.returncode:
            print("Setup could not finish. Check your internet connection and the error above, then try again.")
            return 1
    # Always this folder's own local database, whatever the computer has set.
    env = {name: value for name, value in os.environ.items() if name not in ("DATABASE_URL", "MYLIFE_DATABASE")}
    try:
        return subprocess.run([str(PYTHON), str(ROOT / SCRIPTS[choice])], cwd=ROOT, env=env).returncode
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

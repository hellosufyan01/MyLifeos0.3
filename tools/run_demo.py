"""Start MyLifeOS with a fresh demo database, separate from the user's own data."""
from datetime import datetime
import os
from pathlib import Path
import runpy
import subprocess
import sys
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    # Its own port, so the demo never opens an already running personal copy.
    port = os.environ.get("MYLIFE_DEMO_PORT", "5053")
    url = f"http://127.0.0.1:{port}"
    try:
        with urllib.request.urlopen(url + "/health", timeout=1) as response:
            if b"MyLife OS" in response.read():
                print("The demo is already running at " + url)
                if os.environ.get("MYLIFE_NO_BROWSER") != "1":
                    webbrowser.open(url)
                return 0
    except OSError:
        pass

    # A new file each time: demo dates are always current and rehearsals start clean.
    database = ROOT / "demo-data" / f"demo-{datetime.now():%Y%m%d-%H%M%S}.db"
    seeded = subprocess.run([sys.executable, str(ROOT / "tools" / "seed_demo_database.py"),
                             "--database", str(database)], cwd=ROOT)
    if seeded.returncode:
        return seeded.returncode
    from seed_demo_database import DEMO_EMAIL, DEMO_PASSWORD

    os.environ.pop("DATABASE_URL", None)
    os.environ.pop("MYLIFE_ENV", None)
    os.environ.update(MYLIFE_DATABASE=str(database), MYLIFE_PORT=port, MYLIFE_HOST="127.0.0.1",
                      MYLIFE_DEMO_LOGIN=f"{DEMO_EMAIL} {DEMO_PASSWORD}")
    sys.path.insert(0, str(ROOT))
    print("Demo running at " + url + ". Keep this window open. Your own data is not used.", flush=True)
    runpy.run_path(str(ROOT / "launcher.py"), run_name="__main__")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

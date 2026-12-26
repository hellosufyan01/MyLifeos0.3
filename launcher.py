"""Open the dashboard once the local server is ready."""
import os
import threading
import time
import urllib.request
import webbrowser
from app import app, automatic_backup

port = int(os.environ.get("MYLIFE_PORT", "5052"))
url = f"http://127.0.0.1:{port}"

def running():
    try:
        with urllib.request.urlopen(url + "/health", timeout=1) as response:
            return b"MyLife OS 0.3" in response.read()
    except OSError:
        return False

def open_browser():
    if os.environ.get("MYLIFE_NO_BROWSER") == "1":
        return
    for _ in range(50):
        if running():
            webbrowser.open(url)
            return
        time.sleep(.2)

if __name__ == "__main__":
    if running():
        if os.environ.get("MYLIFE_NO_BROWSER") != "1":
            webbrowser.open(url)
    else:
        automatic_backup()
        threading.Thread(target=open_browser, daemon=True).start()
        if os.environ.get("MYLIFE_TEST_SERVER") == "1":
            from werkzeug.serving import make_server
            server = make_server("127.0.0.1", port, app, threaded=True)
            threading.Timer(8, server.shutdown).start()
            server.serve_forever()
            server.server_close()
        else:
            from planner import start_planner_worker
            worker = start_planner_worker(app)
            try:
                app.run(host=os.environ.get("MYLIFE_HOST", "127.0.0.1"), port=port, debug=False)
            finally:
                worker.set()



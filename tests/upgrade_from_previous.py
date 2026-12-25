"""Write data with the previous release, upgrade it with this one, and compare.

Usage: python tests/upgrade_from_previous.py <checkout-of-previous-release>
Uses a temporary SQLite database, or the empty throwaway database named by
MYLIFE_TEST_DATABASE_URL.
"""
import json
import os
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
previous = Path(sys.argv[1]).resolve()

WRITE = """
    import json, app
    client = app.app.test_client()
    for key, (_, _, fields) in app.SPECS.items():
        values = {n: (s["choices"][0] if s["choices"] else "Old " + key)
                  for n, s in fields.items() if n in ("title", "name")}
        if "amount" in fields: values["amount"] = "12.50"
        assert client.post("/record/" + key, data=values).status_code == 200, key
    assert client.post("/check/1").status_code == 200
    assert client.post("/preferences", data={"name": "Owner"}).status_code == 200
    assert client.post("/api/v1/planner/water", json={"ml": 250}).status_code == 200
    assert client.post("/api/v1/planner/reminders", json={"title": "Old reminder", "when": "2000-01-01T10:00",
                       "repeat": "daily", "operation_id": "old-op"}).status_code == 200
    assert client.post("/api/v1/planner/series", json={"title": "Old series", "frequency": "daily",
                       "day": "2026-01-01"}).status_code == 200
    assert client.post("/api/v1/planner/subtasks", json={"task_id": 1, "title": "Old subtask"}).status_code == 200
    assert client.get("/api/v1/planner").status_code == 200
    print(json.dumps(client.get("/export").json, sort_keys=True))
"""
UPGRADE = """
    import json, app
    with app.app.app_context():
        app.app.extensions["auth"]["create_user"]("owner@example.test", "correct horse battery")
    result = app.app.test_cli_runner().invoke(args=["claim-legacy-data", "owner@example.test", "--yes"])
    assert result.exit_code == 0, result.output
    client = app.app.test_client()
    token = client.post("/api/v1/auth/login", json={"email": "owner@example.test",
                        "password": "correct horse battery"}).json["token"]
    headers = {"Authorization": "Bearer " + token}
    result = {key: client.get("/api/v1/records/" + key, headers=headers).json for key in app.TABLES}
    with app.app.app_context():
        from ownership import acting_as
        user = app.app.extensions["auth"]["find_user"]("owner@example.test")["id"]
        with acting_as(user):
            data = dict(app.export_planner())
            data["checkins"] = [dict(id=c.id, habit_id=c.habit_id, day=c.day, completed=c.completed)
                                for c in app.owned(app.Checkin).order_by(app.Checkin.id)]
            data["preferences"] = [dict(key=p.key, value=p.value) for p in app.owned(app.UserPreference)]
            for key in app.TABLES:
                data[key] = app.rows(key)
    print(json.dumps(data, sort_keys=True))
"""


def run(folder, code, env):
    done = subprocess.run([sys.executable, "-B", "-c", textwrap.dedent(code)], cwd=folder, env=env,
                          capture_output=True, text=True)
    if done.returncode:
        sys.exit(done.stderr)
    return json.loads(done.stdout.strip().splitlines()[-1])


with tempfile.TemporaryDirectory() as temp:
    env = dict(os.environ, MYLIFE_DATABASE=str(Path(temp) / "upgrade.db"))
    env.pop("DATABASE_URL", None)
    if os.environ.get("MYLIFE_TEST_DATABASE_URL"):
        env["DATABASE_URL"] = os.environ["MYLIFE_TEST_DATABASE_URL"]
    old = run(previous, WRITE, env)
    new = run(ROOT, UPGRADE, env)
    compared = [name for name in old if name in new]
    for name in compared:
        assert new[name] == old[name], f"{name} changed:\n{old[name]}\n{new[name]}"
    assert len(compared) >= 20, compared
    print(f"Previous release data intact after upgrade: {len(compared)} collections compared, "
          f"{sum(len(old[name]) for name in compared)} rows")

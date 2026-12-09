import json
import subprocess
import sys
from pathlib import Path

FIX = Path(__file__).parent / "fixtures"
CLI = [sys.executable, "-m", "runverdict"]


def run(args, **kw):
    return subprocess.run(CLI + args, capture_output=True, text=True, timeout=60, **kw)


def test_classify_file_and_exit_code():
    p = run(["classify", str(FIX / "denied.json")])
    assert p.returncode == 10 and "DENIED" in p.stdout


def test_classify_stdin_json():
    p = run(["classify", "--json"], input=(FIX / "success.json").read_text())
    assert p.returncode == 0 and json.loads(p.stdout)["status"] == "ok"


def test_run_missing_command_is_clear_error():
    p = run(["run", "--", "runverdict-no-such-command"])
    assert p.returncode == 127
    assert "cannot start 'runverdict-no-such-command'" in p.stderr
    assert "Traceback" not in p.stderr


def cat_cmd(name):
    return [sys.executable, "-c", f"import sys;sys.stdout.write(open({str(FIX / name)!r}).read())"]


def test_run_passes_output_and_ledger(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    p = run(["run", "--ledger", str(ledger), "--name", "nightly", "--"] + cat_cmd("denied.json"))
    assert p.returncode == 10
    assert json.loads(p.stdout)["permission_denials"]
    entry = json.loads(ledger.read_text().splitlines()[-1])
    assert entry["status"] == "denied" and entry["name"] == "nightly" and entry["denied_tools"]


def test_run_timeout_kills_the_command(tmp_path):
    p = run(["run", "--timeout", "1", "--"] + [sys.executable, "-c", "import time;time.sleep(30)"])
    assert p.returncode == 17 and "TIMEOUT" in p.stderr


def test_lock_prevents_overlap(tmp_path):
    lock = tmp_path / "lock"
    holder = subprocess.Popen(CLI + ["run", "--lock", str(lock), "--"] + [sys.executable, "-c", "import time;time.sleep(5)"],
                              stderr=subprocess.DEVNULL)
    try:
        import time
        time.sleep(1.0)
        p = run(["run", "--lock", str(lock), "--"] + cat_cmd("success.json"))
        assert p.returncode == 20 and p.stdout == ""
    finally:
        holder.kill()


def test_on_fail_hook_gets_the_status(tmp_path):
    out = tmp_path / "hook.txt"
    p = run(["run", "--on-fail", f'echo "$RUNVERDICT_STATUS:$RUNVERDICT_NAME" > {out}', "--name", "x", "--"] + cat_cmd("not_logged_in.json"))
    assert p.returncode == 11
    assert out.read_text().strip() == "auth:x"


def test_on_fail_not_called_when_ok(tmp_path):
    out = tmp_path / "hook.txt"
    p = run(["run", "--on-fail", f"touch {out}", "--"] + cat_cmd("success.json"))
    assert p.returncode == 0 and not out.exists()


def test_run_without_command_is_usage_error():
    assert run(["run"]).returncode == 2

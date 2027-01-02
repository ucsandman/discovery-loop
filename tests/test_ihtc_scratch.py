import json
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from scripts import ihtc_scratch as scratch


@pytest.mark.parametrize(
    ("hour", "minute", "second", "allowed"),
    [(5, 59, 59, False), (6, 0, 0, True), (20, 18, 0, True), (20, 18, 1, False), (20, 30, 0, False)],
)
def test_cutoff(hour, minute, second, allowed):
    now = datetime(2027, 1, 1, hour, minute, second)
    if allowed:
        assert scratch.cutoff(now) == datetime(2027, 1, 1, 20, 30)
    else:
        with pytest.raises(RuntimeError):
            scratch.cutoff(now)


@pytest.mark.parametrize("kind", ["sdu", "lajci"])
def test_worker_command_and_receipt(tmp_path, monkeypatch, kind):
    monkeypatch.setattr(scratch, "cutoff", lambda now: None)
    monkeypatch.setattr(scratch, "check", lambda instance, solution: {"cost": 42})
    removed = []
    monkeypatch.setattr(scratch.isolation, "_remove_container", removed.append)
    seen = {}
    solution = {"patients": [], "nurses": []}
    log = (
        "sa_evaluated_moves=100\nils_evaluated_moves=20\nsearch_seconds=4.5\n"
        if kind == "sdu"
        else "".join(f"cls {i} eval {i + 1} imp 0 zero 0\n" for i in range(7))
    )

    class Process:
        returncode = 0

        def __init__(self, command, stdout, stderr):
            seen["command"] = command
            stage = Path(scratch.isolation._mount_source(command, "/workspace"))
            assert sorted(p.name for p in stage.iterdir()) == ["instance.json"]
            assert json.loads((stage / "instance.json").read_text(encoding="utf-8")) == {"sample": 1}
            stdout.write(json.dumps(solution).encode())
            stderr.write(log.encode())

        def wait(self, timeout):
            seen["timeout"] = timeout
            return 0

    monkeypatch.setattr(scratch.subprocess, "Popen", Process)
    end = datetime.now().astimezone() + timedelta(hours=1)
    image = "sha256:" + "a" * 64
    result = scratch.run_one(kind, "i26", {"sample": 1}, image, tmp_path, end)
    command = seen["command"]
    assert result["status"] == "ok"
    assert result["verification"] == {"cost": 42}
    assert result["evaluated_moves"] == (120 if kind == "sdu" else 28)
    assert result["image_id"] == image
    assert removed == [result["container"]]
    assert command[command.index("--cpus") + 1] == "1"
    assert command[command.index("--workdir") + 1] == "/workspace"
    assert "--read-only" in command and "none" in command
    assert "/tmp:rw,noexec,nosuid,nodev,size=64m" in command
    assert "/output:rw,noexec,nosuid,nodev,size=32m" in command
    assert "timeout" in command[command.index(image) + 3]
    assert f"/usr/local/bin/{kind}" in command
    assert ("NTH=1" in command) == (kind == "lajci")
    assert ("STATS=1" in command) == (kind == "lajci")
    assert 0 < seen["timeout"] <= 635
    directory = tmp_path / f"{kind}-i26"
    assert json.loads((directory / "receipt.json").read_text(encoding="utf-8")) == result
    assert (directory / "raw.log").read_text(encoding="utf-8") == log
    assert json.loads((directory / "solution.json").read_text(encoding="utf-8")) == solution


@pytest.mark.parametrize("timed_out", [False, True])
def test_failure_and_timeout_recorded(tmp_path, monkeypatch, timed_out):
    monkeypatch.setattr(scratch, "cutoff", lambda now: None)
    removed, killed = [], []
    monkeypatch.setattr(scratch.isolation, "_remove_container", removed.append)
    monkeypatch.setattr(scratch.isolation, "_kill_process_tree", killed.append)

    class Process:
        returncode = 1

        def __init__(self, command, stdout, stderr):
            stderr.write(b"solver failed\n")

        def wait(self, timeout):
            if timed_out:
                raise subprocess.TimeoutExpired("docker", timeout)
            return 1

    monkeypatch.setattr(scratch.subprocess, "Popen", Process)
    result = scratch.run_one(
        "sdu", "m26", {}, "sha256:" + "a" * 64, tmp_path, datetime.now().astimezone() + timedelta(hours=1)
    )
    assert result["status"] == "failed"
    assert ("host worker timeout" if timed_out else "solver returned no solution") in result["error"]
    assert removed == [result["container"]]
    assert len(killed) == int(timed_out)
    assert json.loads((tmp_path / "sdu-m26" / "receipt.json").read_text(encoding="utf-8")) == result
    assert (tmp_path / "sdu-m26" / "raw.log").read_text(encoding="utf-8") == "solver failed\n"

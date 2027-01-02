import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from scripts import ihtc_strong as strong


def test_cutoff(monkeypatch):
    class Clock(datetime):
        current = datetime(2027, 1, 1, 5, 59)

        @classmethod
        def now(cls):
            return cls.current

    monkeypatch.setattr(strong, "datetime", Clock)
    with pytest.raises(RuntimeError):
        strong.cutoff(180)
    Clock.current = datetime(2027, 1, 1, 20, 25)
    assert strong.cutoff(180).hour == 20
    Clock.current = datetime(2027, 1, 1, 20, 25, 1)
    with pytest.raises(RuntimeError):
        strong.cutoff(180)


def test_frozen_start_rejects_drift(tmp_path, monkeypatch):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "ihtc-strong-starts.json").write_text(
        json.dumps({"tuning": {"i12": {"instance_hash": "wrong", "solution_hash": "a" * 64, "cost": 1}}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(strong, "ROOT", tmp_path)
    monkeypatch.setattr(strong.cert, "TABLE", {"i12": {"instance_hash": "correct"}})
    with pytest.raises(ValueError, match="instance hash mismatch"):
        strong.frozen_start("i12", {}, False)


@pytest.mark.parametrize("audit", [False, True])
@pytest.mark.parametrize("failure", [None, "missing", "badcost"])
def test_worker_routing_and_receipts(tmp_path, monkeypatch, audit, failure):
    monkeypatch.setattr(strong, "cutoff", lambda seconds: None)
    monkeypatch.setattr(strong.cert, "instance", lambda target: {"instance": target})
    monkeypatch.setattr(strong, "check", lambda instance, solution: {"cost": 9})

    def frozen_start(target, instance, audit, group):
        assert (target, instance, audit, group) == ("i26", {"instance": "i26"}, True, "tuning")
        return b'{"start":true}', {"solution_hash": "x", "cost": 10}

    monkeypatch.setattr(strong, "frozen_start", frozen_start)
    removed = []
    monkeypatch.setattr(strong.isolation, "_remove_container", removed.append)
    seen = {}

    class Process:
        returncode = 0

        def __init__(self, command, stdout, stderr):
            seen["command"] = command
            stage = Path(strong.isolation._mount_source(command, "/workspace"))
            seen["files"] = sorted(p.name for p in stage.iterdir())
            stdout.write(b"{}")
            if failure != "missing":
                count = 100001 if audit else 0
                cost = 8 if failure == "badcost" else 9
                stderr.write(
                    f"evaluated_moves=100001 audited_moves={count} search_seconds=2.0 best_cost={cost}\n".encode()
                )

        def wait(self, timeout):
            assert 0 < timeout <= 215
            return 0

    assert Process.returncode == 0 and callable(Process.wait)
    monkeypatch.setattr(strong.subprocess, "Popen", Process)
    end = datetime.now().astimezone() + timedelta(hours=1)
    result = strong.run_one(
        "i26", 180, 701, 5, audit, "sha256:" + "a" * 64, tmp_path, end, "warm" if audit else "empty"
    )
    command = seen["command"]
    assert seen["files"] == (["instance.json", "start.json"] if audit else ["instance.json"])
    assert ("/workspace/start.json" in command) == audit
    assert ("100000" in command) == audit
    assert command[command.index("--cpus") + 1] == "1"
    assert "/tmp:rw,noexec,nosuid,nodev,size=64m" in command
    assert removed == [result["container"]]
    assert result["status"] == ("ok" if failure is None else "failed")
    assert json.loads((tmp_path / "i26" / "receipt.json").read_text(encoding="utf-8")) == result


def test_audit_rejects_unaccounted_moves(tmp_path, monkeypatch):
    monkeypatch.setattr(strong, "cutoff", lambda seconds: None)
    monkeypatch.setattr(strong.cert, "instance", lambda target: {})
    monkeypatch.setattr(strong, "frozen_start", lambda *args: (b"{}", {"solution_hash": "x", "cost": 1}))
    monkeypatch.setattr(strong.isolation, "_remove_container", lambda name: None)

    class Process:
        returncode = 0

        def __init__(self, command, stdout, stderr):
            stdout.write(b"{}")
            stderr.write(b"evaluated_moves=100001 audited_moves=100000 search_seconds=1 best_cost=1\n")

        def wait(self, timeout):
            assert 0 < timeout <= 215
            return 0

    assert Process.returncode == 0 and callable(Process.wait)
    monkeypatch.setattr(strong.subprocess, "Popen", Process)
    end = datetime.now().astimezone() + timedelta(hours=1)
    result = strong.run_one("i26", 180, 701, 5, True, "sha256:" + "a" * 64, tmp_path, end)
    assert result["status"] == "failed"
    assert "counts differ" in result["error"]


@pytest.mark.parametrize("cp_cost,raises", [(8, False), (10, False), (0, True)])
def test_cp_selection_and_failure(tmp_path, monkeypatch, cp_cost, raises):
    from scripts import ihtc_search

    monkeypatch.setattr(strong, "cutoff", lambda seconds: None)
    monkeypatch.setattr(strong.cert, "instance", lambda target: {})
    monkeypatch.setattr(strong, "frozen_start", lambda *args: (b"{}", {"solution_hash": "x", "cost": 9}))
    monkeypatch.setattr(strong, "check", lambda instance, solution: {"cost": solution["cost"]})
    monkeypatch.setattr(strong.isolation, "_remove_container", lambda name: None)
    monkeypatch.setattr(ihtc_search, "SOURCE", tmp_path / "source.py")
    (tmp_path / "source.py").write_bytes(b"solver")

    def execute(image, target, best, seconds, seed, stop, kinds, solver, *, deadline):
        assert (target, best, seconds, seed, stop, solver) == ("i12", {"cost": 9}, 12, 701, 0, b"solver")
        assert image == "sha256:" + "a" * 64
        assert kinds == ihtc_search.KINDS
        assert deadline == end.timestamp() - 60
        if raises:
            raise RuntimeError("CP failed")
        return {"solution": {"cost": cp_cost}, "cost": cp_cost, "subproblems": 2, "elapsed": 11}

    monkeypatch.setattr(ihtc_search, "execute", execute)

    class Process:
        returncode = 0

        def __init__(self, command, stdout, stderr):
            stdout.write(b'{"cost":9}')
            stderr.write(b"evaluated_moves=5 audited_moves=0 search_seconds=1 best_cost=9\n")

        def wait(self, timeout):
            assert 0 < timeout <= 143
            return 0

    assert Process.returncode == 0 and callable(Process.wait)
    monkeypatch.setattr(strong.subprocess, "Popen", Process)
    end = datetime.now().astimezone() + timedelta(hours=1)
    result = strong.run_one("i12", 108, 701, 5, False, "sha256:" + "a" * 64, tmp_path, end, "warm", True)
    assert result["status"] == ("failed" if raises else "ok")
    assert result["selected_cost"] == (8 if cp_cost == 8 and not raises else 9)
    assert result["cp"]["status"] == ("failed" if raises else "ok")


def test_tune_runs_three_fixed_waves(tmp_path, monkeypatch):
    import sys
    import threading

    monkeypatch.setattr(sys, "argv", ["ihtc_strong.py", "--tune"])
    cutoff_calls = []
    end = datetime.now().astimezone() + timedelta(hours=1)
    monkeypatch.setattr(strong, "cutoff", lambda seconds: cutoff_calls.append(seconds) or end)
    monkeypatch.setattr(strong.cert, "RUNS", tmp_path)

    def inspect_image(*args, **kwargs):
        assert args == (["docker", "image", "inspect", strong.IMAGE, "--format", "{{.Id}}"],)
        assert kwargs == {"capture_output": True, "text": True, "timeout": 15, "check": True}
        return type("Result", (), {"stdout": "sha256:" + "a" * 64})()

    monkeypatch.setattr(strong.subprocess, "run", inspect_image)
    calls = []
    lock = threading.Lock()

    def fake_run(target, budget, seed, temp, audit, image, folder, deadline, start_mode, cp):
        assert not audit
        assert image == "sha256:" + "a" * 64
        assert deadline == end
        with lock:
            calls.append((folder.name, target, budget, seed, temp, start_mode, cp))
        return {"status": "ok"}

    monkeypatch.setattr(strong, "run_one", fake_run)
    assert strong.main() == 0
    assert cutoff_calls == [420, 420]
    assert len(calls) == 12
    for index, (arm, mode, temp, budget, cp) in enumerate(strong.ARMS):
        wave = calls[index * 4 : (index + 1) * 4]
        assert {row[1] for row in wave} == set(strong.TUNING)
        assert all((row[0], *row[2:]) == (arm, budget, 701, temp, mode, cp) for row in wave)

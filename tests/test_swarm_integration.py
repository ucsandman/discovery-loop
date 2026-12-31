"""Exercise the real orchestration with offline transports, including provider and worker loss."""

import json
import threading
import urllib.error
import urllib.request

import pytest

import dashboard
from research_state import read_json
import swarm
import swarm_evidence as ev
import swarm_report


@pytest.fixture
def simulated(monkeypatch):
    def preflight(*, start_docker):
        assert start_docker is False
        return {"ok": True, "details": {"image_id": "sha256:fixture"}}

    def verify_fixture(*args, image, **kwargs):
        assert image == "sha256:fixture"
        return ev.fixture_runner(3 if "reference" in args[1] else 2)(*args, **kwargs)

    def block(*args, **kwargs):
        pytest.fail("unexpected provider transport")

    monkeypatch.setattr(ev.isolation, "preflight", preflight)
    monkeypatch.setattr(ev.isolation, "run_solver", verify_fixture)
    monkeypatch.setattr(swarm.providers, "_run_cli", block)
    monkeypatch.setattr(swarm.providers, "auth_status", block)
    monkeypatch.setattr(swarm.providers, "call_model", block)
    monkeypatch.setattr(swarm, "paused", lambda root: False)


def test_live_path_mock_preserves_private_breakers_and_charges(simulated, tmp_path, monkeypatch):
    calls = []

    def fake(prompt, *, provider, model, ledger, max_cost, **kwargs):
        assert provider == "openai" and model == cfg["model"]["model"]
        assert "private-error" not in prompt
        peer = ledger.path.parent.name
        calls.append(peer)
        ticket = ledger.reserve(max_cost, "fixture")
        if peer == "peer-0":
            ledger.settle(ticket, 0)
            return {"error": "private-error", "error_kind": "quota_exhausted", "cost": 0, "usage": {}}
        ledger.settle(ticket, None)
        return {"code": f"X = {len(calls)}", "usage": {"input_tokens": 17}, "error": None}

    cfg = ev.config("fake", "B", 1, 6, 5, True)
    monkeypatch.setattr(swarm.providers, "call_model", fake)
    result = swarm.run(cfg, tmp_path)
    row = result["rows"][0]
    assert not result["complete"] and row["lost"] == 2
    assert calls == ["peer-0", "peer-1", "peer-2", "peer-1", "peer-2"]
    assert row["physical_calls"] == 5 and row["usage"] == {"input_tokens": 68}
    assert row["charged_units"] == 0.6 and row["reported_units"] == 0 and row["cash_billed"] is None
    assert row["cells"] == 36 and row["unique_valid"] == 4
    home = tmp_path / "fake" / "block-0" / "B"
    for i in range(3):
        journal = read_json(home / f"peer-{i}" / "routing.json")
        assert bool(journal["model_breakers"]) == (i == 0)
    assert swarm.run(cfg, tmp_path) == result and len(calls) == 5


def test_restart_does_not_retry_outstanding_subscription_slot(simulated, tmp_path, monkeypatch):
    calls = []

    def cancel(prompt, ledger, max_cost, **kwargs):
        calls.append(prompt)
        ledger.reserve(max_cost, "cancelled")
        raise KeyboardInterrupt()

    cfg = ev.config("cancel", "D", 1, 1, 5, True)
    monkeypatch.setattr(swarm.providers, "call_model", cancel)
    with pytest.raises(KeyboardInterrupt):
        swarm.run(cfg, tmp_path)
    result = swarm.run(cfg, tmp_path)
    row = result["rows"][0]
    assert len(calls) == 1 and not result["complete"]
    assert row["lost"] == row["unsettled"] == row["physical_calls"] == 1
    assert row["charged_units"] == 0.15 and row["evaluations"] == 0


def test_retryable_zero_cost_failure_cannot_expand_call_allowance(simulated, tmp_path, monkeypatch):
    count = []

    def transient(prompt, **kwargs):
        count.append(1)
        return {"error": "timeout", "error_kind": "timeout", "cost": 0.0, "usage": {}}

    monkeypatch.setattr(swarm.providers, "call_model", transient)
    result = swarm.run(ev.config("retry", "A", 1, 1, 5, True), tmp_path)
    assert count == [1] and result["rows"][0]["lost"] == 1


def test_pilot_cap_checked_before_worker(simulated):
    with pytest.raises(ValueError, match="allowance"):
        ev.config("large", "ABCD", 4, 9, 5, True)


def test_dashboard_replay_cannot_activate_subscription(tmp_path, monkeypatch):
    monkeypatch.setattr(swarm.providers, "call_model", lambda *a, **k: pytest.fail("provider called"))
    monkeypatch.setattr(ev.isolation, "preflight", lambda **k: pytest.fail("Docker called"))
    server = dashboard.create_server(root=tmp_path, port=0, csrf_token="fixture")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{server.server_address[1]}"

    def replay(body, token="fixture"):
        request = urllib.request.Request(
            origin + "/api/swarm/replay",
            json.dumps(body).encode(),
            {"Origin": origin, "X-CSRF-Token": token, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.status
        except urllib.error.HTTPError as error:
            return error.code

    try:
        assert replay({"strategy": "C"}, token="bad") == 403
        assert replay({"strategy": "C", "subscription": True}) == 400
        assert replay({"strategy": "../escape"}) == 400
        assert replay({"strategy": "C"}) == 200
        with urllib.request.urlopen(origin + "/api/swarm", timeout=5) as response:
            data = json.load(response)
        assert data["studies"][0]["mode"] == "synthetic replay"
        assert data["studies"][0]["rows"][0]["adoptions"] > 0
        assert "solver.py" not in json.dumps(data)
        receipt = tmp_path / "runs" / "swarm" / "dashboard-c" / "comparison.json"
        receipt.write_text("{}")
        assert swarm_report.dashboard(tmp_path) == {"studies": [], "rejected": 1}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_matched_fixture_same_work_and_real_delivered_ancestry(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("matched replay must stay offline")

    monkeypatch.setattr(swarm.providers, "call_model", forbidden)
    monkeypatch.setattr(ev.isolation, "run_solver", forbidden)
    cfg = ev.config("matched", "ABCD", 1, 9, 5, False, fixture="matched")
    result = swarm.run(cfg, tmp_path)
    assert result["complete"] and result["matched_counts_and_charges"]
    assert {row["cells"] for row in result["rows"]} == {72}
    assert result["contrasts"]["C-A"]["paired"] == [0]
    row = next(row for row in result["rows"] if row["arm"] == "C")
    assert row["trace"][4]["sent"]["reason"] == "output_rejected"
    donor = row["trace"][7]["plan"]["adopted"]
    program = tmp_path / "matched" / "block-0" / "C" / "peer-1" / "slot-7" / "solver.py"
    assert donor in program.read_text()
    assert row["trace"][6]["status"] == "duplicate"
    assert not (tmp_path / "matched" / "block-0" / "C" / "peer-0" / "slot-6" / "development.json").exists()


def test_declared_private_split_stops_before_generation(monkeypatch):
    monkeypatch.setattr(ev.problem, "RELEASE_HOLDOUT", ["hidden-999"])
    with pytest.raises(ValueError, match="contract"):
        ev.config("sealed", "ABCD", 1, 9, 5, False)


def test_busy_run_has_only_one_writer(tmp_path):
    cfg = ev.config("busy", "C", 1, 1, 5, False)
    with swarm.FileLock(tmp_path / "busy" / ".writer.lock"):
        with pytest.raises(TimeoutError):
            swarm.run(cfg, tmp_path)
    assert not (tmp_path / "busy" / "manifest.json").exists()

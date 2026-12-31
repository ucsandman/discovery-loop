import pytest
from delivery import assemble, verify_package, ready


def test_sample_is_verifiable_but_never_ready(tmp_path):
    folder = assemble(tmp_path, None, sample=True)
    assert verify_package(tmp_path, "SAMPLE")["sample"]
    assert ready(tmp_path) == []
    assert "SAMPLE" in (folder / "DRAFT.txt").read_text()
    (folder / "DRAFT.txt").write_text("new")
    with pytest.raises(ValueError, match="hash"):
        verify_package(tmp_path, "SAMPLE")


def test_reject_traversal(tmp_path):
    with pytest.raises(ValueError):
        verify_package(tmp_path, "../other")


def test_hash_approval_then_tamper(tmp_path, monkeypatch):
    import json
    import problem_loader
    from types import SimpleNamespace
    from delivery import digest
    from research_state import atomic_json

    root = tmp_path / "runs/research/example/cvrp"
    root.mkdir(parents=True)
    source = root / "evidence.json"
    solver = root / "solver.py"
    solution = root / "result.json"
    solver.write_bytes(b"# artificial fixture")
    solution.write_bytes(b'{"cost":2}')

    def rel(p):
        return p.relative_to(tmp_path).as_posix()

    def score(path, _target):
        return json.loads(open(path).read())["cost"], {}

    plugin = SimpleNamespace(
        TARGETS=["demo"], records_load=lambda: {"demo": 3}, evaluate=score, beats=lambda a, b: a < b
    )
    monkeypatch.setattr(problem_loader, "load_problem", lambda name: plugin)
    h = digest(solver.read_bytes())
    evidence = dict(
        problem="cvrp",
        status="completed",
        confirmed=True,
        publishable=True,
        claim_type="benchmark_record",
        candidate_path=rel(solver),
        candidate_hash=h,
        artifacts={rel(solution): digest(solution.read_bytes())},
        artifact_targets={rel(solution): "demo"},
    )
    atomic_json(source, evidence)
    folder = assemble(tmp_path, source)
    assert ready(tmp_path) == []
    atomic_json(
        tmp_path / "runs/research/approvals" / (h + ".json"),
        dict(
            approved=True,
            evidence_path=rel(source),
            evidence_hash=digest(source.read_bytes()),
            candidate_path=rel(solver),
            candidate_hash=h,
        ),
    )
    assert ready(tmp_path) == [dict(problem="cvrp", folder=rel(folder))]
    (folder / "solver.py").write_bytes(b"changed")
    assert ready(tmp_path) == []

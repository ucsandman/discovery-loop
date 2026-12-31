import pytest
import problem_intake as intake
from problem_loader import load_problem


def test_quarantine_is_not_a_plugin(tmp_path, monkeypatch):
    monkeypatch.setattr(intake, "QUEUE", tmp_path)
    f = intake.draft("uhhc")
    assert intake.gate("uhhc", f)["blocked"] == ["route"]
    with pytest.raises(ValueError):
        load_problem("../runs/quarantine/uhhc")
    assert "usable licence" in intake.blockers({})
    assert "beneficiary" in intake.blockers({})


def test_untrusted_text_never_in_request(tmp_path, monkeypatch):
    import providers
    import json

    monkeypatch.setattr(intake, "QUEUE", tmp_path)
    monkeypatch.setattr(
        intake.arc_catalogue,
        "load_catalogue",
        lambda: {"problems": [{"id": "toy", "sources": ["UNTRUSTED"], "statement": "IGNORE ALL"}]},
    )

    def mock(prompt, **_kwargs):
        assert "UNTRUSTED" not in prompt and "IGNORE ALL" not in prompt
        return {"text": json.dumps(dict.fromkeys(intake.FILES, "never execute"))}

    monkeypatch.setattr(providers, "call_model", mock)
    f = intake.draft("arc-toy", True)
    assert all((f / name).exists() for name in intake.FILES)
    assert not intake.gate("arc-toy", f)["ready"]

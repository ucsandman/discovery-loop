from free_tools import describe, attach, summarize, MISSING


def test_comparison_cannot_be_invented():
    pair = dict(target="one", seed=12, candidate_value=3, incumbent_value=5)
    e = dict(problem="cvrp", external=describe("cvrp", 4, 1), confirmation={"pairs": [pair]})
    attach(e, {"one": 3})
    assert summarize(e) == MISSING
    e["baseline"] = {"rows": [dict(target="one", seed=12, value=4)]}
    attach(e, {})
    assert "incumbent 5, candidate 3, reference 4" in summarize(e)
    assert e["external"]["status"] == "matched"


def test_published_cost_is_not_equal_compute():
    e = dict(
        problem="ihtc_b",
        external=describe("ihtc_b", 3, 1),
        confirmation={"pairs": [dict(target="i01", seed=3, candidate_value=1)]},
    )
    attach(e, {"i01": 3842})
    assert e["external"]["status"] == "reference only"
    assert summarize({}) == MISSING

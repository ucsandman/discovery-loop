import pytest
from problems.ihtc_b.certificate import qualify


def decision(cost=99, official=99, violations=0, local=0, date="2026-12-30", cell=100, file=101):
    return qualify(
        dict(target="i01", author="Example", cost=102),
        dict(target="i01", downloaded=date, cell=cell, cost=file),
        dict(violations=local, cost=cost),
        dict(violations=violations, cost=official),
        "2026-12-30",
    )


@pytest.mark.parametrize(
    "change",
    [
        dict(cost=100, official=100),
        dict(violations=1),
        dict(local=1),
        dict(date="2026-12-29"),
        dict(official=98),
        dict(file=99, cell=101),
    ],
)
def test_reject(change):
    with pytest.raises(ValueError):
        decision(**change)


def test_single_schedule_certificate():
    assert decision() == "improved solution for instance i01, starting from the solution by Example"

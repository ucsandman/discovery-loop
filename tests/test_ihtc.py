import pytest
from problems.ihtc.cases import cases
from problems.ihtc.verify import check


@pytest.mark.parametrize("name,instance,solution", list(cases()))
def test_hard_constraints(name, instance, solution):
    if name == "valid":
        result = check(instance, solution)
        assert result["cost"] == 7 and len(result["components"]) == 8
    else:
        with pytest.raises(ValueError, match=name):
            check(instance, solution)

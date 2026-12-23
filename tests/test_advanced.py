import pytest

import taskview


@pytest.mark.parametrize(
    "advanced, shown",
    [
        (False, ["profiles", "tools", "tests"]),
        (True, ["profiles", "tools", "laboratory", "code", "tests"]),
    ],
)
def test_sections(advanced, shown):
    assert [key for _, key in taskview.sections(advanced)] == shown

import pytest

import i18n


@pytest.mark.parametrize(
    "settings, system, expected",
    [
        ({"language": "en"}, "ru", "en"),
        ({"language": "ru"}, "de", "ru"),
        ({}, "ru", "ru"),
        ({}, "uk", "ru"),
        ({}, "kk", "ru"),
        ({}, "de", "en"),
        ({"language": "xx"}, "fr", "en"),
        (None, "be", "ru"),
    ],
)
def test_choose(settings, system, expected):
    assert i18n.choose(settings, system=lambda: system) == expected

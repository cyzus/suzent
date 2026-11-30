import pytest

from suzent.utils import format_elapsed


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [(0, "0s"), (42.4, "42s"), (125, "2m 05s"), (3725, "1h 02m 05s"), (-3, "0s")],
)
def test_format_elapsed(seconds, expected):
    assert format_elapsed(seconds) == expected

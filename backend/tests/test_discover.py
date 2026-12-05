from datetime import date

import pytest

from agent.discover import in_window, window_start


class Settings:
    def __init__(self, value: object = None) -> None:
        self.value = value

    def get(self, model: type, key: str) -> object:
        return None if self.value is None else model(key=key, value=self.value)


def test_the_window_is_twelve_months_unless_configured() -> None:
    assert window_start(Settings(), date(2026, 12, 5)) == date(2025, 12, 5)
    assert window_start(Settings(1), date(2026, 3, 31)) == date(2026, 2, 28)
    for wrong in (0, "12", 1.5):
        with pytest.raises(ValueError):
            window_start(Settings(wrong), date(2026, 12, 5))


@pytest.mark.parametrize(
    ("published", "year", "inside"),
    [
        (date(2026, 1, 1), 2026, True),
        (date(2025, 12, 4), 2025, False),
        (None, 2025, True),  # only the year: it may be as late as 31 December
        (None, 2024, False),
        (None, None, True),  # no date: a missed case costs more than noise
    ],
)
def test_in_window(published: date | None, year: int | None, inside: bool) -> None:
    assert in_window(published, year, date(2025, 12, 5)) is inside
